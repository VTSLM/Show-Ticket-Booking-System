"""FR-13: retry a booking with another payment method without double charging."""
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from routers import payments
from services import payment_retry

BOOKING_ID = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"
USER = {"id": "270baccb-3b2a-45ae-a3ad-75aa64426d66"}
ORDER_ID = "order_fixture"


@pytest.mark.parametrize(
    "statuses, state, allowed",
    [
        ([], "none", True),
        (["failed"], "failed", True),
        (["failed", "failed"], "failed", True),
        (["failed", "authorized"], "pending", False),
        (["created"], "pending", False),
        (["failed", "captured"], "captured", False),
        (["refunded"], "captured", False),
    ],
)
def test_attempts_are_combined_into_one_state(statuses, state, allowed):
    attempts = [{"id": f"pay_{i}", "status": s, "created_at": i} for i, s in enumerate(statuses)]
    out = payment_retry.describe(payment_retry.classify(attempts), attempts, ORDER_ID)
    assert out["state"] == state
    assert out["retry_allowed"] is allowed
    assert out["verify_available"] is (state in ("pending", "captured"))


def test_failed_attempt_reports_method_and_reason():
    attempts = [
        {"id": "pay_1", "status": "failed", "method": "card", "error_description": "Card declined", "created_at": 1},
        {"id": "pay_2", "status": "failed", "method": "upi", "error_description": "UPI timed out", "created_at": 2},
    ]
    out = payment_retry.describe(payment_retry.classify(attempts), attempts, ORDER_ID)
    assert out["last_method"] == "upi" and out["last_error"] == "UPI timed out" and out["attempts"] == 2


@pytest.mark.asyncio
async def test_unreachable_gateway_is_treated_as_pending(audit_rows):
    conn = AsyncMock()
    client = Mock()
    client.order.payments.side_effect = TimeoutError("read timed out")

    out = await payment_retry.check_attempts(conn, client, BOOKING_ID, order_id=ORDER_ID)

    assert out["state"] == "unknown" and out["retry_allowed"] is False and out["verify_available"] is True
    assert client.order.payments.call_args.kwargs["timeout"] == payment_retry.STATUS_TIMEOUT_SECONDS
    assert audit_rows[-1].outcome == "gateway_error"


@pytest.mark.asyncio
async def test_no_open_order_means_first_attempt():
    conn = AsyncMock()
    conn.fetchval.return_value = None
    out = await payment_retry.check_attempts(conn, Mock(), BOOKING_ID)
    assert out["state"] == "none" and out["retry_allowed"] is True


def _checkout_conn(*, existing=True):
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("450.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": None, "event_terms": None},
        {"id": "accepted"},
        {"razorpay_order_id": ORDER_ID, "status": "created", "amount": Decimal("450.00")} if existing else None,
    ]
    conn.fetch.return_value = []
    conn.fetchval.return_value = True
    return conn


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["authorized", "captured"])
async def test_checkout_will_not_reopen_while_money_may_be_taken(monkeypatch, status):
    provider = Mock()
    provider.order.payments.return_value = {"items": [{"id": "pay_1", "status": status}]}
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
    monkeypatch.setattr(payments, "fetch_order_payments", AsyncMock(return_value=[{"id": "pay_1", "status": status}]))

    with pytest.raises(HTTPException) as exc:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, _checkout_conn())

    assert exc.value.status_code == 409
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
async def test_checkout_reopens_same_order_after_failure_so_method_can_change(monkeypatch):
    provider = Mock()
    provider.order.payments.return_value = {"items": [{"id": "pay_1", "status": "failed", "method": "card"}]}
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
    monkeypatch.setattr(payments, "fetch_order_payments", AsyncMock(return_value=[{"id": "pay_1", "status": "failed"}]))

    res = await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, _checkout_conn())

    assert res["razorpay_order_id"] == ORDER_ID and res["reused_order"] is True
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
async def test_attempts_endpoint_checks_ownership_and_booking_state(monkeypatch):
    monkeypatch.setattr(payments, "get_razorpay", lambda: Mock())
    conn = AsyncMock()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await payments.get_payment_attempts(BOOKING_ID, USER, conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"status": "confirmed"}
    out = await payments.get_payment_attempts(BOOKING_ID, USER, conn)
    assert out["retry_allowed"] is False and out["booking_status"] == "confirmed"
    assert "user_id = $2" in conn.fetchrow.call_args.args[0]


@pytest.mark.asyncio
async def test_gateway_rate_limit_returns_retryable_503_and_creates_nothing(monkeypatch, audit_rows):
    """NFR-08: a throttled order creation is retryable and leaves no half-made order."""
    import razorpay

    provider = Mock()
    provider.order.create.side_effect = razorpay.errors.BadRequestError("Too many requests")
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
    monkeypatch.setattr(payments, "RAZORPAY_KEY_ID", "rzp_test_stub")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "test-only")
    conn = _checkout_conn(existing=False)

    with pytest.raises(HTTPException) as exc:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert exc.value.status_code == 503 and exc.value.headers == {"Retry-After": "5"}
    conn.execute.assert_not_awaited()
    assert audit_rows[-1].outcome == "gateway_error"


def test_unrecognized_provider_attempt_does_not_allow_another_charge():
    out = payment_retry.describe(payment_retry.classify([{"status": "unexpected"}]), [], ORDER_ID)
    assert out["state"] == "unknown" and out["retry_allowed"] is False
