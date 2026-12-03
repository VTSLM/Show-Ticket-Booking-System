import json
import re
from dataclasses import dataclass

from fastapi import HTTPException

HOLD_MINUTES = 10
ORDER_ID = re.compile(r"order_[A-Za-z0-9]{1,94}")
PAYMENT_ID = re.compile(r"pay_[A-Za-z0-9]{1,96}")
ACTIVE_ORDER_STATES = ("created", "verification_pending", "authorized")


@dataclass(frozen=True)
class GatewayPayment:
    order_id: str
    payment_id: str
    amount_paise: int
    currency: str
    status: str

    @classmethod
    def from_entity(cls, raw: dict):
        order_id, payment_id = raw.get("order_id"), raw.get("id")
        amount, currency, status = raw.get("amount"), raw.get("currency"), raw.get("status")
        if (not isinstance(order_id, str) or not ORDER_ID.fullmatch(order_id)
                or not isinstance(payment_id, str) or not PAYMENT_ID.fullmatch(payment_id)
                or type(amount) is not int or not 0 < amount < 10**11
                or not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)
                or status not in ("created", "authorized", "captured", "refunded", "failed")):
            return None
        return cls(order_id, payment_id, amount, currency, status)


async def _locked_seats(conn, booking_id, user_id):
    return await conn.fetch(
        """SELECT ss.id, ss.payment_booking_id,
                  ss.status = 'locked' AND ss.locked_by = $2::uuid
                  AND ss.locked_until > clock_timestamp() AS held
           FROM booking_seats bs JOIN show_seats ss ON ss.id = bs.show_seat_id
           WHERE bs.booking_id = $1::uuid ORDER BY ss.id FOR UPDATE OF ss""",
        booking_id, user_id,
    )


async def _has_standing(conn, booking_id):
    return await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM booking_zones WHERE booking_id = $1::uuid)", booking_id,
    )


async def reserve_checkout_seats(conn, booking_id: str, user_id: str) -> None:
    seats = await _locked_seats(conn, booking_id, user_id)
    if not seats:
        if not await _has_standing(conn, booking_id):
            raise HTTPException(409, "This booking has no inventory reserved.")
        return
    if any(str(seat["payment_booking_id"]) != booking_id
           and (seat["payment_booking_id"] is not None or not seat["held"]) for seat in seats):
        raise HTTPException(409, "Your seat reservation is unavailable. Select your seats again.")
    await conn.execute(
        "UPDATE show_seats SET payment_booking_id = $1::uuid WHERE id = ANY($2::uuid[])",
        booking_id, [seat["id"] for seat in seats],
    )


async def get_locked_order(conn, order_id: str):
    # Take the booking lock first, just as checkout and expiry do.
    return await conn.fetchrow(
        """SELECT po.id AS order_row_id, po.status AS order_status,
                  po.amount AS order_amount, po.currency, po.razorpay_order_id,
                  b.id AS booking_id, b.status AS booking_status, b.user_id, b.show_id,
                  b.total_amount, s.status = 'scheduled' AND s.start_time > clock_timestamp() AS show_open,
                  b.created_at <= clock_timestamp() - make_interval(mins => $2) AS due
           FROM payment_orders po JOIN bookings b ON b.id = po.booking_id
           JOIN shows s ON s.id = b.show_id
           WHERE po.razorpay_order_id = $1 FOR UPDATE OF b""",
        order_id, HOLD_MINUTES,
    )


async def existing_receipt(conn, booking_id, payment_id=None):
    return await conn.fetchval(
        """SELECT r.receipt_number FROM receipts r
           JOIN payments p ON p.id = r.payment_id
           WHERE p.booking_id = $1::uuid AND p.status IN ('successful', 'refunded')
             AND ($2::varchar IS NULL OR p.transaction_id = $2)
           ORDER BY r.issued_at LIMIT 1""",
        booking_id, payment_id,
    )


async def _record_exception(conn, order, payment, reason):
    await conn.execute(
        """INSERT INTO payment_capture_exceptions
             (razorpay_payment_id, payment_order_id, amount_paise, currency, reason)
           VALUES ($1, $2, $3, $4, $5) ON CONFLICT (razorpay_payment_id) DO NOTHING""",
        payment.payment_id, order["order_row_id"], payment.amount_paise, payment.currency, reason,
    )
    await conn.execute(
        """UPDATE payment_orders SET status = 'successful_needs_review'
           WHERE id = $1 AND status <> 'successful'""", order["order_row_id"],
    )
    if order["booking_status"] == "pending":
        await release_booking(conn, order["booking_id"], order["show_id"])
    return "needs_review"


async def _notify_seats(conn, show_id, seat_ids, event_type):
    # Bound each NOTIFY payload. Postgres rejects payloads over 8 KB.
    for offset in range(0, len(seat_ids), 100):
        # Delivered after commit to every app replica, including the one processing the payment.
        payload = json.dumps({
            "show_id": str(show_id),
            "message": {"type": event_type, "seat_ids": [str(seat_id) for seat_id in seat_ids[offset:offset + 100]]},
        })
        await conn.execute("SELECT pg_notify('seat_events', $1)", payload)


async def finalize_capture(conn, order, payment: GatewayPayment) -> str:
    """Apply a verified captured payment while the booking row is locked."""
    booking_id = order["booking_id"]
    if payment.status != "captured" or payment.order_id != order["razorpay_order_id"]:
        raise ValueError("Expected a captured payment for the locked order")
    if await existing_receipt(conn, booking_id, payment.payment_id):
        return "confirmed"
    if (payment.currency != "INR" or payment.currency != order["currency"]
            or payment.amount_paise != order["order_amount"] * 100
            or payment.amount_paise != order["total_amount"] * 100):
        return await _record_exception(conn, order, payment, "amount_or_currency_mismatch")
    if order["booking_status"] != "pending" or not order["show_open"]:
        return await _record_exception(conn, order, payment, "booking_unavailable")

    seats = await _locked_seats(conn, booking_id, order["user_id"])
    if any(seat["payment_booking_id"] != booking_id
           and (seat["payment_booking_id"] is not None or not seat["held"] or order["due"])
           for seat in seats):
        return await _record_exception(conn, order, payment, "seat_hold_lost")
    if not seats and not await _has_standing(conn, booking_id):
        return await _record_exception(conn, order, payment, "inventory_unavailable")

    seat_ids = [seat["id"] for seat in seats]
    if seat_ids:
        await conn.execute(
            """UPDATE show_seats SET status = 'booked', payment_booking_id = NULL,
                 locked_by = NULL, locked_until = NULL, locked_price = NULL WHERE id = ANY($1::uuid[])""",
            seat_ids,
        )
    await conn.execute(
        "UPDATE bookings SET status = 'confirmed', booked_at = now(), updated_at = now() WHERE id = $1",
        booking_id,
    )
    payment_row = await conn.fetchval(
        """INSERT INTO payments (booking_id, transaction_id, payment_order_id, razorpay_payment_id,
                                 amount, currency, payment_method, status, paid_at)
           VALUES ($1, $2, $3, $2, $4, 'INR', 'razorpay', 'successful', now()) RETURNING id""",
        booking_id, payment.payment_id, order["order_row_id"], order["order_amount"],
    )
    await conn.execute(
        "INSERT INTO receipts (receipt_number, payment_id) VALUES ($1, $2)",
        f"TF-{str(booking_id)[:8].upper()}-{payment.payment_id[-6:]}", payment_row,
    )
    await conn.execute(
        """INSERT INTO tickets (booking_id, user_id, show_id, qr_code_data, status)
           VALUES ($1, $2, $3, $4, 'valid') ON CONFLICT (booking_id) DO NOTHING""",
        booking_id, order["user_id"], order["show_id"], f"TICKETFLOW:{booking_id}",
    )
    await conn.execute(
        """UPDATE payment_orders SET status = 'successful', next_ticket_email_at = now()
           WHERE id = $1""", order["order_row_id"],
    )
    await _notify_seats(conn, order["show_id"], seat_ids, "booked")
    return "confirmed"


async def release_booking(conn, booking_id, show_id) -> None:
    """Expire a locked pending booking and release its inventory exactly once."""
    expired = await conn.fetchval(
        """UPDATE bookings SET status = 'expired', updated_at = now()
           WHERE id = $1 AND status = 'pending' RETURNING id""", booking_id,
    )
    if not expired:
        return
    seats = await conn.fetch(
        """UPDATE show_seats SET status = 'available', payment_booking_id = NULL,
                  locked_by = NULL, locked_until = NULL, locked_price = NULL
           WHERE payment_booking_id = $1 RETURNING id""", booking_id,
    )
    await conn.execute(
        """UPDATE show_zones z SET booked_count = z.booked_count - bz.quantity
           FROM booking_zones bz WHERE bz.booking_id = $1 AND bz.zone_id = z.id""", booking_id,
    )
    await conn.execute(
        """UPDATE payment_orders SET status = 'cancelled' WHERE booking_id = $1
           AND status IN ('created', 'verification_pending', 'authorized')""", booking_id,
    )
    await _notify_seats(conn, show_id, [seat["id"] for seat in seats], "release")
