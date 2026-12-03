import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from routers import payments
from services.payment_audit import AuditEvent
from services import payment_recovery as recovery
from services.payment_gateway import GatewayUnavailable

SECRET = "fixture-signing-secret"
ORDER_ID = "order_checkout"
PAYMENT_ID = "pay_checkout"
BOOKING_ID = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"
USER = {"id": "270baccb-3b2a-45ae-a3ad-75aa64426d66"}


def signed_event(*, event_status="captured", age=0):
    body = json.dumps({
        "event": f"payment.{event_status}",
        "created_at": int(time.time()) - age,
        "payload": {"payment": {"entity": {
            "id": PAYMENT_ID, "order_id": ORDER_ID, "amount": 4900, "currency": "INR",
            "status": event_status, "email": "unlogged@example.invalid", "contact": "unlogged-contact",
        }}},
    }).encode()
    return body, hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_webhook_stores_only_allowlisted_fields():
    conn = AsyncMock()
    conn.fetchval.return_value = "event_1"
    body, signature = signed_event(age=3600)

    audit = AuditEvent("payment.webhook", source="webhook")
    assert await recovery.queue_webhook(conn, body, signature, SECRET, "event_1", audit=audit) == "queued"
    sql, event_id, fingerprint, event_type, order_id, payment_id, amount, currency, _ = conn.fetchval.call_args.args
    assert (event_id, event_type, order_id, payment_id, amount, currency) == (
        "event_1", "payment.captured", ORDER_ID, PAYMENT_ID, 4900, "INR",
    )
    assert fingerprint == hashlib.sha256(body).hexdigest()
    assert "ON CONFLICT DO NOTHING" in sql
    assert audit.gateway_event_id == "event_1"
    assert audit.gateway_order_id == ORDER_ID
    assert audit.request == {"event": "payment.captured"}


@pytest.mark.asyncio
async def test_non_ascii_signature_is_rejected_without_writing():
    conn = AsyncMock()
    body, _ = signed_event()
    with pytest.raises(HTTPException) as error:
        await recovery.queue_webhook(conn, body, "é" * 64, SECRET, "event_1")
    assert error.value.status_code == 400
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("age, valid_signature, event_id", [(0, False, "event_a"), (8 * 86400, True, "event_a"),
                                                            (-600, True, "event_a"), (0, True, None)])
async def test_invalid_or_stale_callbacks_never_enter_the_queue(age, valid_signature, event_id):
    conn = AsyncMock()
    body, signature = signed_event(age=age)
    with pytest.raises(HTTPException) as error:
        await recovery.queue_webhook(conn, body, signature if valid_signature else "wrong", SECRET, event_id)
    assert error.value.status_code == 400
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_duplicate_webhook_is_acknowledged():
    conn = AsyncMock()
    conn.fetchval.return_value = None
    body, signature = signed_event()
    assert await recovery.queue_webhook(conn, body, signature, SECRET, "event_1") == "duplicate"


@pytest.mark.asyncio
async def test_lookup_failure_schedules_durable_recovery(monkeypatch):
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": "internal-id", "razorpay_order_id": ORDER_ID, "recovery_attempts": 2}
    monkeypatch.setattr(recovery, "check_order", AsyncMock(side_effect=GatewayUnavailable))

    await recovery.recover_one_order(conn)

    sql, internal_id, delay = conn.execute.await_args.args
    assert "recovery_attempts + 1" in sql
    assert (internal_id, delay) == ("internal-id", 20)


@pytest.mark.asyncio
async def test_browser_callback_keeps_unavailable_payment_pending(monkeypatch, audit_rows):
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", SECRET)
    monkeypatch.setattr(payments, "check_order", AsyncMock(side_effect=GatewayUnavailable))
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.side_effect = [
        {"user_id": USER["id"], "status": "pending"},
        {"status": "pending", "order_status": "verification_pending"},
    ]
    conn.fetchval.return_value = "internal-id"
    signature = hmac.new(SECRET.encode(), f"{ORDER_ID}|{PAYMENT_ID}".encode(), hashlib.sha256).hexdigest()
    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID, razorpay_payment_id=PAYMENT_ID, razorpay_signature=signature,
    )

    result = await payments.verify_payment(BOOKING_ID, request, USER, conn)

    assert result == {"booking_id": BOOKING_ID, "status": "pending"}
    assert "next_recovery_at = now()" in conn.execute.await_args.args[0]
    assert audit_rows[-1].outcome == "gateway_error"
