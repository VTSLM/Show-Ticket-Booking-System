import asyncio
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
import time

from fastapi import HTTPException

from services.booking_payments import (
    ACTIVE_ORDER_STATES, HOLD_MINUTES, GatewayPayment, finalize_capture, get_locked_order, release_booking,
)
from services.payment_audit import AuditEvent, audited
from services.payment_gateway import GatewayUnavailable, fetch_order_payments, log_operation
from services.refund_service import verify_razorpay_webhook_signature

logger = logging.getLogger("uvicorn.error.payment_recovery")
SUPPORTED_EVENTS = {"payment.captured": "captured", "payment.failed": "failed"}


async def queue_webhook(conn, body, signature, secret, event_id, *, audit=None):
    started = time.monotonic()
    if (not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{64}", signature)
            or not verify_razorpay_webhook_signature(body, signature, secret)):
        log_operation("webhook", "invalid_signature", started)
        raise HTTPException(400, "Invalid webhook signature")
    try:
        payload = json.loads(body)
        event = payload["event"]
        if not isinstance(event, str):
            raise ValueError()
        if event not in SUPPORTED_EVENTS:
            log_operation("webhook", "ignored", started)
            return "ignored"
        created_at = payload["created_at"]
        entity = payload["payload"]["payment"]["entity"]
        if not isinstance(entity, dict):
            raise ValueError()
        payment = GatewayPayment.from_entity(entity)
        if (payment is None or payment.status != SUPPORTED_EVENTS[event]
                or type(created_at) is not int
                or not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", event_id)):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        log_operation("webhook", "invalid_event", started)
        raise HTTPException(400, "Invalid payment event") from None

    # Allow the provider's delayed retry window. The timestamp is part of the signed body.
    now = time.time()
    if not now - 7 * 86400 <= created_at <= now + 300:
        log_operation("webhook", "outside_event_window", started, order_id=payment.order_id)
        raise HTTPException(400, "Payment event timestamp outside accepted window")
    if audit is not None:
        audit.gateway_event_id = event_id
        audit.gateway_order_id = payment.order_id
        audit.gateway_payment_id = payment.payment_id
        audit.amount_paise = payment.amount_paise
        audit.currency = payment.currency
        audit.request = {"event": event}

    inserted = await conn.fetchval(
        """INSERT INTO payment_webhook_events
             (event_id, body_sha256, event_type, razorpay_order_id, razorpay_payment_id,
              amount_paise, currency, provider_created_at)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
           ON CONFLICT DO NOTHING RETURNING event_id""",
        event_id, hashlib.sha256(body).hexdigest(), event, payment.order_id, payment.payment_id,
        payment.amount_paise, payment.currency, datetime.fromtimestamp(created_at, timezone.utc),
    )
    outcome = "queued" if inserted else "duplicate"
    log_operation("webhook", outcome, started, order_id=payment.order_id, payment_id=payment.payment_id,
                  amount_paise=payment.amount_paise, currency=payment.currency)
    return outcome


def _retry_seconds(attempts):
    return min(300, 5 * 2 ** min(attempts, 6))


async def process_webhook(conn):
    row = None
    try:
        async with conn.transaction():
            row = await conn.fetchrow(
                """SELECT * FROM payment_webhook_events
                   WHERE processed_at IS NULL AND next_attempt_at <= now()
                   ORDER BY next_attempt_at, event_id LIMIT 1 FOR UPDATE SKIP LOCKED"""
            )
            if not row:
                return False
            order_id = row["razorpay_order_id"]
            order = await get_locked_order(conn, order_id)
            if order is None and row["attempts"] < 4:
                # Allow for a callback arriving before the order transaction is committed.
                await _retry_webhook(conn, row)
                return True
            outcome = "unknown_order"
            if order and row["event_type"] == "payment.captured":
                payment = GatewayPayment(
                    order_id, row["razorpay_payment_id"], row["amount_paise"], row["currency"], "captured",
                )
                outcome = await finalize_capture(conn, order, payment)
            elif order:
                # A failed attempt can be followed by a successful capture for the same order.
                await conn.execute(
                    """UPDATE payment_orders SET next_recovery_at = now()
                       WHERE id = $1 AND status IN ('created', 'verification_pending', 'authorized')""",
                    order["order_row_id"],
                )
                outcome = "failure_observed"
            await conn.execute(
                "UPDATE payment_webhook_events SET processed_at = now(), outcome = $2 WHERE event_id = $1",
                row["event_id"], outcome,
            )
        logger.info("payment operation=apply_webhook event_id=%s outcome=%s", row["event_id"], outcome)
    except Exception as exc:
        if row is None:
            raise
        await _retry_webhook(conn, row)
        logger.warning("Payment webhook will retry event_id=%s error_type=%s", row["event_id"], type(exc).__name__)
    return True


async def _retry_webhook(conn, row):
    await conn.execute(
        """UPDATE payment_webhook_events SET attempts = attempts + 1,
                  next_attempt_at = now() + make_interval(secs => $2)
           WHERE event_id = $1 AND processed_at IS NULL""",
        row["event_id"], _retry_seconds(row["attempts"]),
    )


async def check_order(conn, order_id, *, expire=False):
    """Fetch independently of DB locks. Unavailable/unrecognized status never means unpaid."""
    audit = AuditEvent("payment.recovery.lookup", source="job" if expire else "gateway",
                       gateway_order_id=order_id, request={"order_id": order_id})
    async with audited(audit):
        try:
            items = await fetch_order_payments(order_id)
            payments = [GatewayPayment.from_entity(item) for item in items]
            if any(payment is None or payment.order_id != order_id for payment in payments):
                raise GatewayUnavailable()
        except GatewayUnavailable:
            audit.outcome = "gateway_error"
            raise
        audit.response = {"count": len(payments), "attempts": [
            {"payment_id": p.payment_id, "status": p.status} for p in payments
        ]}

    async with conn.transaction():
        order = await get_locked_order(conn, order_id)
        if not order:
            return
        captures = [payment for payment in payments if payment.status == "captured"]
        if captures:
            # Re-read under the same booking lock for each capture so only the first can issue a ticket.
            for payment in captures:
                await finalize_capture(conn, order, payment)
                order = await get_locked_order(conn, order_id)
            return
        if order["order_status"] not in ACTIVE_ORDER_STATES or order["booking_status"] != "pending":
            return
        # An unsettled authorization must keep inventory protected.
        if any(payment.status in ("created", "authorized") for payment in payments):
            await conn.execute(
                """UPDATE payment_orders SET status = 'verification_pending',
                       next_recovery_at = now() + interval '30 seconds' WHERE id = $1""",
                order["order_row_id"],
            )
            return
        if expire and (order["due"] or not order["show_open"]):
            await release_booking(conn, order["booking_id"], order["show_id"])
        else:
            await conn.execute(
                """UPDATE payment_orders SET status = CASE WHEN $2 THEN 'created' ELSE status END,
                       recovery_attempts = 0,
                       next_recovery_at = now() + interval '30 seconds' WHERE id = $1""",
                order["order_row_id"], bool(payments) and all(payment.status == "failed" for payment in payments),
            )


async def expire_no_order(conn):
    async with conn.transaction():
        # Recheck after locking because checkout might have created an order while the worker waited.
        row = await conn.fetchrow(
            """SELECT b.id, b.show_id FROM bookings b
               WHERE b.status = 'pending' AND b.created_at <= now() - make_interval(mins => $1)
                 AND NOT EXISTS (SELECT 1 FROM payment_orders po WHERE po.booking_id = b.id)
               ORDER BY b.created_at LIMIT 1 FOR UPDATE OF b SKIP LOCKED""", HOLD_MINUTES,
        )
        if not row:
            return False
        if not await conn.fetchval("SELECT EXISTS(SELECT 1 FROM payment_orders WHERE booking_id = $1)", row["id"]):
            await release_booking(conn, row["id"], row["show_id"])
        return True


async def recover_one_order(conn):
    # Claim a temporary lease before talking to Razorpay. A crashed replica leaves a recoverable row.
    row = await conn.fetchrow(
        """UPDATE payment_orders SET next_recovery_at = now() + interval '1 minute'
           WHERE id = (
             SELECT po.id FROM payment_orders po JOIN bookings b ON b.id = po.booking_id
             WHERE po.status IN ('created','verification_pending','authorized') AND b.status = 'pending'
               AND po.next_recovery_at <= now()
             ORDER BY po.next_recovery_at LIMIT 1 FOR UPDATE OF po SKIP LOCKED
           )
           RETURNING id, razorpay_order_id, recovery_attempts"""
    )
    if not row:
        return
    try:
        await check_order(conn, row["razorpay_order_id"], expire=True)
    except Exception as exc:
        await conn.execute(
            """UPDATE payment_orders SET recovery_attempts = recovery_attempts + 1,
                       next_recovery_at = now() + make_interval(secs => $2)
               WHERE id = $1 AND status IN ('created','verification_pending','authorized')""",
            row["id"], _retry_seconds(row["recovery_attempts"]),
        )
        logger.warning("Payment recovery will retry order_id=%s attempt=%s error_type=%s",
                       row["razorpay_order_id"], row["recovery_attempts"] + 1, type(exc).__name__)


async def deliver_one_ticket_email(conn, send_booking_email):
    row = await conn.fetchrow(
        """UPDATE payment_orders SET next_ticket_email_at = now() + interval '2 minutes'
           WHERE id = (
             SELECT id FROM payment_orders WHERE next_ticket_email_at <= now()
             ORDER BY next_ticket_email_at LIMIT 1 FOR UPDATE SKIP LOCKED
           )
           RETURNING id, booking_id, created_by, ticket_email_attempts"""
    )
    if not row:
        return
    try:
        await send_booking_email(conn, str(row["booking_id"]), str(row["created_by"]))
    except Exception as exc:
        attempts = row["ticket_email_attempts"] + 1
        await conn.execute(
            """UPDATE payment_orders SET ticket_email_attempts = $2,
                       next_ticket_email_at = CASE WHEN $2 < 8 THEN now() + make_interval(secs => $3) END
               WHERE id = $1""",
            row["id"], attempts, _retry_seconds(attempts),
        )
        logger.warning("Payment ticket email delivery failed booking_id=%s attempt=%s error_type=%s",
                       row["booking_id"], attempts, type(exc).__name__)
    else:
        await conn.execute("UPDATE payment_orders SET next_ticket_email_at = NULL WHERE id = $1", row["id"])


async def run_payment_recovery(pool, send_booking_email):
    async def run(action, *args):
        while True:
            try:
                async with pool.acquire() as conn:
                    if await action(conn, *args):
                        continue
            except Exception as exc:
                logger.warning("Payment worker action=%s error_type=%s", action.__name__, type(exc).__name__)
            await asyncio.sleep(2)

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(run(process_webhook))
        tasks.create_task(run(expire_no_order))
        tasks.create_task(run(recover_one_order))
        tasks.create_task(run(deliver_one_ticket_email, send_booking_email))
