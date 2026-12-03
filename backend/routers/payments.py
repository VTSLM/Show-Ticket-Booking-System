import hmac
import hashlib
import time
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from requests.exceptions import RequestException
import asyncpg
import razorpay
from database import get_conn
from dependencies import get_current_user
from config import RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET
from path_ids import is_uuid

from services.booking_payments import HOLD_MINUTES, ORDER_ID, PAYMENT_ID, existing_receipt, reserve_checkout_seats
from services.payment_gateway import GatewayUnavailable, fetch_order_payments, log_operation
from services import payment_retry
from services.payment_audit import AuditEvent, audited
from services.payment_recovery import check_order, queue_webhook
from services.terms_service import resolve_show_terms, check_terms_acceptance

router = APIRouter(prefix="/api/payments", tags=["payments"])

def get_razorpay():
    return razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))


def _is_rate_limited(exc: Exception) -> bool:
    text = str(exc).lower()
    return "too many requests" in text or "rate limit" in text


class CreateOrderRequest(BaseModel):
    booking_id: str


@router.get("/booking/{booking_id}")
async def get_payment_for_booking(
    booking_id: str,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn)
):
    row = await conn.fetchrow(
        """SELECT p.*, b.total_amount, b.status as booking_status
           FROM payments p
           JOIN bookings b ON b.id = p.booking_id
           WHERE p.booking_id = $1 AND b.user_id = $2""",
        booking_id, str(current_user["id"])
    )
    if not row:
        raise HTTPException(status_code=404, detail="No payment found for this booking")
    return dict(row)


@router.get("/booking/{booking_id}/attempts")
async def get_payment_attempts(
    booking_id: str,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn),
):
    """Whether the customer may pay again, possibly with another method (FR-13)."""
    booking = await conn.fetchrow(
        "SELECT status FROM bookings WHERE id = $1::uuid AND user_id = $2::uuid",
        booking_id, str(current_user["id"]),
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking["status"] != "pending":
        return {"booking_status": booking["status"], "state": None, "retry_allowed": False,
                "verify_available": False, "message": f"This booking is {booking['status']}."}
    result = await payment_retry.check_attempts(
        conn, None, booking_id, str(current_user["id"]), lookup=fetch_order_payments,
    )
    return {"booking_status": "pending", **result}


@router.post("/orders")
async def create_order(
    req: CreateOrderRequest,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn)
):
    event = AuditEvent(
        "payment.order.create", booking_id=req.booking_id, actor_user_id=str(current_user["id"]),
        request={"booking_id": req.booking_id},
    )
    async with audited(event):
        result = await _create_order(req, current_user, conn)
        event.gateway_order_id = result["razorpay_order_id"]
        event.amount_paise = result["amount"]
        event.currency = result["currency"]
        event.response = {"order_id": result["razorpay_order_id"], "amount": result["amount"],
                          "reused": result.get("reused_order", False)}
        return result


async def _create_order(req: CreateOrderRequest, current_user: dict, conn: asyncpg.Connection) -> dict:
    user_id = str(current_user["id"])
    if not is_uuid(req.booking_id):
        raise HTTPException(404, "Booking not found")
    async with conn.transaction():
        # Serialize checkout requests for the same booking, including retries.
        booking = await conn.fetchrow(
            """SELECT b.*, b.created_at > clock_timestamp() - make_interval(mins => $3)
                       AND s.status = 'scheduled' AND s.start_time > clock_timestamp() AS checkout_open
               FROM bookings b JOIN shows s ON s.id = b.show_id
               WHERE b.id = $1 AND b.user_id = $2 FOR UPDATE OF b""",
            req.booking_id, user_id, HOLD_MINUTES,
        )
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
        if booking["status"] != "pending":
            raise HTTPException(status_code=400, detail=f"Booking is {booking['status']}, cannot pay")

        amount_paise = round(booking["total_amount"] * 100)
        if amount_paise <= 0:
            raise HTTPException(status_code=400, detail="Online payment requires a booking total greater than ₹0.")
        if not booking["checkout_open"]:
            raise HTTPException(409, "This booking has expired. Select tickets again.")

        show_meta = await conn.fetchrow(
            """SELECT sh.terms_and_conditions AS show_terms, e.terms_and_conditions AS event_terms
               FROM shows sh JOIN events e ON e.id = sh.event_id WHERE sh.id = $1::uuid""",
            booking["show_id"],
        )
        _, active_hash, _ = resolve_show_terms(
            show_meta.get("show_terms") if show_meta else None,
            show_meta.get("event_terms") if show_meta else None,
        )
        if not await check_terms_acceptance(conn, user_id, str(booking["show_id"]), active_hash, req.booking_id):
            raise HTTPException(
                status_code=403,
                detail="Show Terms and Conditions must be accepted before initiating payment.",
            )

        previous_order = await conn.fetchrow(
            """SELECT razorpay_order_id, status, amount FROM payment_orders
               WHERE booking_id = $1 AND status IN
                 ('created','verification_pending','authorized','successful_needs_review')
               ORDER BY created_at DESC LIMIT 1""", req.booking_id,
        )
        if previous_order and (previous_order["status"] != "created"
                               or previous_order["amount"] != booking["total_amount"]):
            raise HTTPException(409, "Your previous payment is still being checked.")
        await reserve_checkout_seats(conn, req.booking_id, user_id)
        order_id = previous_order["razorpay_order_id"] if previous_order else None
        reused_order = bool(order_id)
        if order_id:
            attempts = await payment_retry.check_attempts(
                conn, None, req.booking_id, user_id, order_id, lookup=fetch_order_payments,
            )
            if not attempts["retry_allowed"]:
                raise HTTPException(409, attempts["message"])
        if not order_id:
            if not RAZORPAY_KEY_ID.startswith("rzp_test_") or not RAZORPAY_KEY_SECRET:
                raise HTTPException(503, "Razorpay Test Mode is not configured.")
            started = time.monotonic()
            try:
                order = await run_in_threadpool(
                    get_razorpay().order.create,
                    {
                        "amount": amount_paise,
                        "currency": "INR",
                        "receipt": f"tf_{req.booking_id[:8]}",
                        "notes": {"booking_id": req.booking_id},
                    },
                    timeout=10,
                )
            except razorpay.errors.BadRequestError as exc:
                if _is_rate_limited(exc):
                    log_operation("create_order", "rate_limited", started)
                    raise HTTPException(503, "Payments are busy right now. Please try again in a few seconds.",
                                        headers={"Retry-After": "5"}) from exc
                log_operation("create_order", "rejected", started)
                raise HTTPException(
                    status_code=502, detail="Razorpay could not open checkout. Please try again or contact support."
                ) from exc
            except (razorpay.errors.ServerError, razorpay.errors.GatewayError, RequestException) as exc:
                log_operation("create_order", "unavailable", started)
                raise HTTPException(
                    status_code=503, detail="Razorpay is temporarily unavailable. Please try again shortly."
                ) from exc

            order_id = order.get("id") if isinstance(order, dict) else None
            if (not isinstance(order_id, str) or not ORDER_ID.fullmatch(order_id)
                    or order.get("amount") != amount_paise or order.get("currency") != "INR"):
                log_operation("create_order", "invalid_response", started)
                raise HTTPException(502, "Razorpay returned an invalid order.")
            log_operation("create_order", "created", started, order_id=order_id,
                          amount_paise=amount_paise, currency="INR")
            await conn.execute(
                """INSERT INTO payment_orders
                   (booking_id, razorpay_order_id, amount, currency, status, created_by, next_recovery_at)
                   VALUES ($1, $2, $3, 'INR', 'created', $4, now() + interval '30 seconds')""",
                req.booking_id, order_id, booking["total_amount"], user_id,
            )

    return {
        "razorpay_order_id": order_id,
        "amount": amount_paise,
        "currency": "INR",
        "key_id": RAZORPAY_KEY_ID,
        "booking_id": req.booking_id,
        "reused_order": reused_order,
    }


class VerifyRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@router.post("/webhook")
async def payment_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(None),
    x_razorpay_event_id: str | None = Header(None),
    conn: asyncpg.Connection = Depends(get_conn),
):
    if not RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(503, "Razorpay webhook secret is not configured")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 65536:
            raise HTTPException(413, "Payment event is too large")
    event = AuditEvent("payment.webhook", source="webhook")
    async with audited(event):
        outcome = await queue_webhook(
            conn, bytes(body), x_razorpay_signature, RAZORPAY_WEBHOOK_SECRET, x_razorpay_event_id, audit=event,
        )
        event.response = {"status": outcome}
        return event.response


@router.get("/orders/{booking_id}/status")
async def payment_status(
    booking_id: str,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn),
):
    booking = await conn.fetchrow(
        """SELECT b.status, po.status AS order_status FROM bookings b
           LEFT JOIN LATERAL (
               SELECT status FROM payment_orders WHERE booking_id = b.id
               ORDER BY created_at DESC LIMIT 1
           ) po ON true
           WHERE b.id = $1::uuid AND b.user_id = $2::uuid""", booking_id, str(current_user["id"]),
    )
    if not booking:
        raise HTTPException(404, "Booking not found")
    result = {"booking_id": booking_id, "status": str(booking["status"])}
    if booking["status"] == "confirmed":
        result.update(status="success", receipt_number=await existing_receipt(conn, booking_id))
    elif booking["order_status"] == "successful_needs_review":
        result["status"] = "needs_review"
    elif booking["status"] == "pending":
        result["status"] = "pending" if booking["order_status"] in ("verification_pending", "authorized") else "open"
    return result


@router.post("/orders/{booking_id}/verify")
async def verify_payment(
    booking_id: str,
    req: VerifyRequest,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn)
):
    event = AuditEvent(
        "payment.verify", booking_id=booking_id, actor_user_id=str(current_user["id"]),
        gateway_order_id=req.razorpay_order_id, gateway_payment_id=req.razorpay_payment_id,
        request={"order_id": req.razorpay_order_id, "payment_id": req.razorpay_payment_id},
    )
    async with audited(event):
        result = await _verify_payment(booking_id, req, current_user, conn, audit=event)
        event.response = {"status": result["status"], "receipt": result.get("receipt_number")}
        if event.outcome == "success" and result["status"] != "success":
            event.outcome = "pending" if result["status"] in ("pending", "needs_review") else "rejected"
        return result


async def _verify_payment(
    booking_id: str, req: VerifyRequest, current_user: dict, conn: asyncpg.Connection, *, audit: AuditEvent,
) -> dict:
    started = time.monotonic()
    if (not RAZORPAY_KEY_SECRET or not ORDER_ID.fullmatch(req.razorpay_order_id)
            or not PAYMENT_ID.fullmatch(req.razorpay_payment_id)):
        log_operation("verify_checkout", "invalid_input", started)
        raise HTTPException(400, "Invalid payment verification")
    expected = hmac.new(
        RAZORPAY_KEY_SECRET.encode(),
        f"{req.razorpay_order_id}|{req.razorpay_payment_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected.encode(), req.razorpay_signature.encode()):
        log_operation("verify_checkout", "invalid_signature", started)
        raise HTTPException(400, "Invalid payment signature")

    async with conn.transaction():
        booking = await conn.fetchrow(
            "SELECT user_id, status FROM bookings WHERE id = $1::uuid FOR UPDATE", booking_id,
        )
        if not booking or str(booking["user_id"]) != str(current_user["id"]):
            raise HTTPException(404, "Booking not found")
        if not await conn.fetchval(
            "SELECT id FROM payment_orders WHERE razorpay_order_id = $1 AND booking_id = $2::uuid",
            req.razorpay_order_id, booking_id,
        ):
            raise HTTPException(400, "Payment order does not match booking")

        if booking["status"] == "confirmed":
            receipt_number = await existing_receipt(conn, booking_id, req.razorpay_payment_id)
            if receipt_number:
                log_operation("verify_checkout", "already_confirmed", started,
                              order_id=req.razorpay_order_id, payment_id=req.razorpay_payment_id)
                return {"status": "success", "booking_id": booking_id, "receipt_number": receipt_number}

        if booking["status"] == "pending":
            await conn.execute(
                """UPDATE payment_orders SET status = 'verification_pending', next_recovery_at = now()
                   WHERE razorpay_order_id = $1 AND status IN ('created', 'verification_pending', 'authorized')""",
                req.razorpay_order_id,
            )

    try:
        await check_order(conn, req.razorpay_order_id)
    except GatewayUnavailable:
        # The scheduled worker can still recover the attempt after this request ends.
        audit.outcome = "gateway_error"
    result = await payment_status(booking_id, current_user, conn)
    log_operation("verify_checkout", result["status"], started,
                  order_id=req.razorpay_order_id, payment_id=req.razorpay_payment_id)
    return result


@router.get("/receipts/{receipt_number}")
async def get_receipt(
    receipt_number: str,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn)
):
    row = await conn.fetchrow(
        """SELECT r.*, b.total_amount, b.user_id,
                  p.transaction_id as razorpay_payment_id
           FROM receipts r
           JOIN payments p ON p.id = r.payment_id
           JOIN bookings b ON b.id = p.booking_id
           WHERE r.receipt_number=$1 AND b.user_id=$2""",
        receipt_number, str(current_user["id"])
    )
    if not row:
        raise HTTPException(status_code=404, detail="Receipt not found")
    return dict(row)
