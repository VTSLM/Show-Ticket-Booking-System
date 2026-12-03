"""Let a customer retry a booking with another payment method (payment gateway FR-13).

Before checkout opens again, the outcome of every earlier attempt on the
booking's open Razorpay order is checked. A new charge is allowed only when
no earlier attempt can still take money: none exists, or all of them failed.
While an attempt is pending (authorized but not captured, or the gateway
cannot be reached), the customer can only re-check, never pay again.
"""
from __future__ import annotations

from typing import Optional

import asyncpg
from starlette.concurrency import run_in_threadpool

from services.payment_audit import AuditEvent, audited

NONE = "none"          # no earlier attempt: open checkout
FAILED = "failed"      # every earlier attempt failed: safe to retry
PENDING = "pending"    # an attempt may still complete: re-check only
CAPTURED = "captured"  # money taken: never charge again
UNKNOWN = "unknown"    # gateway unreachable: treat as pending

STATUS_TIMEOUT_SECONDS = 10

MESSAGES = {
    NONE: "You can pay for this booking.",
    FAILED: "Your last payment did not go through. You can try again with another payment method.",
    PENDING: "Your last payment is still being processed. Check again in a moment before paying again.",
    CAPTURED: "We have received your payment and are confirming your booking.",
    UNKNOWN: "We could not check your last payment. Check again in a moment before paying again.",
}

OPEN_ORDER_SQL = """
    SELECT razorpay_order_id FROM payment_orders
    WHERE booking_id = $1::uuid AND status IN ('created', 'verification_pending', 'authorized')
    ORDER BY created_at DESC LIMIT 1
"""


def classify(payments: list[dict]) -> str:
    """Combine every attempt on an order into one state."""
    statuses = {str(p.get("status") or "").lower() for p in payments}
    if statuses & {"captured", "refunded"}:
        return CAPTURED
    if statuses & {"authorized", "created", "pending"}:
        return PENDING
    if not payments:
        return NONE
    return FAILED if statuses == {"failed"} else UNKNOWN


def describe(state: str, payments: list[dict], order_id: Optional[str]) -> dict:
    latest = max(payments, key=lambda p: int(p.get("created_at") or 0), default=None)
    return {
        "state": state,
        "retry_allowed": state in (NONE, FAILED),
        "verify_available": state in (PENDING, UNKNOWN, CAPTURED),
        "message": MESSAGES[state],
        "order_id": order_id,
        "attempts": len(payments),
        "last_method": latest.get("method") if latest else None,
        "last_error": (latest.get("error_description") if latest and state == FAILED else None),
    }


async def check_attempts(
    conn: asyncpg.Connection, client, booking_id: str, user_id: Optional[str] = None,
    order_id: Optional[str] = None,
    *, lookup=None,
) -> dict:
    """State of earlier attempts on the booking's open order."""
    order_id = order_id or await conn.fetchval(OPEN_ORDER_SQL, booking_id)
    if not order_id:
        return describe(NONE, [], None)
    event = AuditEvent("payment.attempts.check", booking_id=booking_id, actor_user_id=user_id,
                       gateway_order_id=order_id, request={"order_id": order_id})
    try:
        async with audited(event):
            if lookup is None:
                res = await run_in_threadpool(client.order.payments, order_id, timeout=STATUS_TIMEOUT_SECONDS)
                payments = res.get("items")
            else:
                payments = await lookup(order_id)
            if not isinstance(payments, list) or any(not isinstance(p, dict) for p in payments):
                raise ValueError("Invalid Razorpay attempt list")
            state = classify(payments)
            event.response = {"state": state, "attempts": [
                {"id": p.get("id"), "status": p.get("status"), "method": p.get("method")} for p in payments
            ]}
            if state in (PENDING, CAPTURED, UNKNOWN):
                event.outcome = "pending"
    except Exception:
        return describe(UNKNOWN, [], order_id)
    return describe(state, payments, order_id)
