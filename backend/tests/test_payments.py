import hashlib
import hmac
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from requests.exceptions import Timeout

from routers import payments

BOOKING_ID = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"
USER = {"id": "270baccb-3b2a-45ae-a3ad-75aa64426d66"}
ORDER_ID = "order_fixture"
PAYMENT_ID = "pay_fixture"


@pytest.fixture
def checkout(monkeypatch):
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("450.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": None, "event_terms": None},
        {"id": "accepted"},
        None,
    ]
    conn.fetch.return_value = []
    conn.fetchval.return_value = True  # Standing allocation was reserved at booking creation.
    provider = Mock()
    provider.order.create.return_value = {"id": ORDER_ID, "amount": 45000, "currency": "INR"}
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
    monkeypatch.setattr(payments, "fetch_order_payments", AsyncMock(return_value=[]))
    monkeypatch.setattr(payments, "RAZORPAY_KEY_ID", "rzp_test_stub")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "test-only")
    return conn, provider


@pytest.mark.asyncio
async def test_checkout_uses_paise_and_persists_order(checkout):
    conn, provider = checkout

    response = await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert response["amount"] == 45000
    assert response["razorpay_order_id"] == ORDER_ID
    assert provider.order.create.call_args.args[0]["amount"] == 45000
    conn.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_checkout_reuses_the_pending_order(checkout):
    conn, provider = checkout
    responses = list(conn.fetchrow.side_effect)
    responses[-1] = {"razorpay_order_id": ORDER_ID, "status": "created", "amount": Decimal("450.00")}
    conn.fetchrow.side_effect = responses

    response = await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert response["razorpay_order_id"] == ORDER_ID
    provider.order.create.assert_not_called()
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_verification_pending_blocks_another_checkout(checkout):
    conn, provider = checkout
    responses = list(conn.fetchrow.side_effect)
    responses[-1] = {"razorpay_order_id": ORDER_ID, "status": "verification_pending", "amount": Decimal("450.00")}
    conn.fetchrow.side_effect = responses

    with pytest.raises(HTTPException, match="still being checked") as error:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert error.value.status_code == 409
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
async def test_zero_price_is_rejected_before_calling_razorpay(checkout):
    conn, provider = checkout
    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = {"status": "pending", "total_amount": Decimal("0.00")}

    with pytest.raises(HTTPException, match="greater than ₹0") as error:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert error.value.status_code == 400
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider_error", "status"),
    [(payments.razorpay.errors.BadRequestError("private provider detail"), 502), (Timeout(), 503)],
)
async def test_provider_errors_return_recoverable_responses(checkout, provider_error, status):
    conn, provider = checkout
    provider.order.create.side_effect = provider_error

    with pytest.raises(HTTPException) as error:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert error.value.status_code == status
    assert "private provider detail" not in error.value.detail
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_verification_retry_returns_existing_receipt_without_writes(monkeypatch):
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "unit-test-signing-key")
    signature = hmac.new(
        b"unit-test-signing-key", f"{ORDER_ID}|{PAYMENT_ID}".encode(), hashlib.sha256
    ).hexdigest()
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.return_value = {"user_id": USER["id"], "status": "confirmed"}
    conn.fetchval.side_effect = ["payment-order-id", "receipt-1"]
    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID, razorpay_payment_id=PAYMENT_ID, razorpay_signature=signature,
    )

    result = await payments.verify_payment(BOOKING_ID, request, USER, conn)

    assert result["receipt_number"] == "receipt-1"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_payments_routes_auth_validation_and_success_paths(monkeypatch):
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "unit-test-signing-key")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_ID", "rzp_test_unit")

    # 1. GET /api/payments/booking/{booking_id}
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": "p1", "booking_id": BOOKING_ID, "status": "successful"}
    res = await payments.get_payment_for_booking(BOOKING_ID, USER, conn)
    assert res["id"] == "p1"

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as err:
        await payments.get_payment_for_booking(BOOKING_ID, USER, conn)
    assert err.value.status_code == 404

    # 2. create_order guards (404 missing booking, 400 non-pending, 403 unaccepted terms)
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as err:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)
    assert err.value.status_code == 404

    conn.fetchrow.return_value = {"status": "confirmed", "total_amount": Decimal("100.00")}
    with pytest.raises(HTTPException) as err:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)
    assert err.value.status_code == 400

    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("100.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": "Must carry ID", "event_terms": None},
        None,
        None,
    ]
    conn.fetchval.return_value = None
    with pytest.raises(HTTPException) as err:
        await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)
    assert err.value.status_code == 403

    # 3. verify_payment guards (404 missing/other user, 400 order mismatch, 400 bad sig, gateway recovery / 200 success)
    sig = hmac.new(b"unit-test-signing-key", f"{ORDER_ID}|{PAYMENT_ID}".encode(), hashlib.sha256).hexdigest()
    req = payments.VerifyRequest(razorpay_order_id=ORDER_ID, razorpay_payment_id=PAYMENT_ID, razorpay_signature=sig)

    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as err:
        await payments.verify_payment(BOOKING_ID, req, USER, conn)
    assert err.value.status_code == 404

    conn.fetchrow.return_value = {"user_id": "other-user", "status": "pending"}
    with pytest.raises(HTTPException) as err:
        await payments.verify_payment(BOOKING_ID, req, USER, conn)
    assert err.value.status_code == 404

    conn.fetchrow.return_value = {"user_id": USER["id"], "status": "pending"}
    conn.fetchval.return_value = None
    with pytest.raises(HTTPException) as err:
        await payments.verify_payment(BOOKING_ID, req, USER, conn)
    assert err.value.status_code == 400

    conn.fetchval.return_value = "po-1"
    bad_req = payments.VerifyRequest(razorpay_order_id=ORDER_ID, razorpay_payment_id=PAYMENT_ID, razorpay_signature="bad")
    with pytest.raises(HTTPException) as err:
        await payments.verify_payment(BOOKING_ID, bad_req, USER, conn)
    assert err.value.status_code == 400

    # GatewayUnavailable during check_order degrades cleanly to pending status
    monkeypatch.setattr(payments, "check_order", AsyncMock(side_effect=payments.GatewayUnavailable("timeout")))
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.side_effect = [
        {"user_id": USER["id"], "status": "pending"},
        {"status": "pending", "order_status": "verification_pending"},
    ]
    conn.fetchval.return_value = "po-1"
    pending_res = await payments.verify_payment(BOOKING_ID, req, USER, conn)
    assert pending_res == {"booking_id": BOOKING_ID, "status": "pending"}

    # Successful fresh verification via check_order + payment_status
    monkeypatch.setattr(payments, "check_order", AsyncMock(return_value=None))
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.side_effect = [
        {"user_id": USER["id"], "status": "pending"},
        {"status": "confirmed", "order_status": "paid"},
    ]
    conn.fetchval.side_effect = ["po-1", f"TF-{BOOKING_ID[:8].upper()}-{PAYMENT_ID[-6:]}"]
    ok = await payments.verify_payment(BOOKING_ID, req, USER, conn)
    assert ok == {
        "status": "success",
        "booking_id": BOOKING_ID,
        "receipt_number": f"TF-{BOOKING_ID[:8].upper()}-{PAYMENT_ID[-6:]}",
    }

    # 4. GET /api/payments/receipts/{receipt_number}
    conn = AsyncMock()
    conn.fetchrow.return_value = {"receipt_number": "TF-1", "total_amount": Decimal("450.00")}
    assert (await payments.get_receipt("TF-1", USER, conn))["receipt_number"] == "TF-1"
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as err:
        await payments.get_receipt("TF-MISSING", USER, conn)
    assert err.value.status_code == 404
