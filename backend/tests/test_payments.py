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
        {"status": "pending", "total_amount": Decimal("450.00"), "show_id": "show-1"},
        {"show_terms": None, "event_terms": None},
        {"id": "accepted"},
    ]
    conn.fetchval.return_value = None
    provider = Mock()
    provider.order.create.return_value = {"id": ORDER_ID}
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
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
    conn.fetchval.return_value = ORDER_ID

    response = await payments.create_order(payments.CreateOrderRequest(booking_id=BOOKING_ID), USER, conn)

    assert response["razorpay_order_id"] == ORDER_ID
    provider.order.create.assert_not_called()
    conn.execute.assert_not_awaited()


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

# ---------------------------------------------------------------------------
# Additional white-box coverage tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_razorpay_returns_client(monkeypatch):
    """F05-WB-01: get_razorpay creates a Razorpay client."""
    client = Mock()

    monkeypatch.setattr(payments.razorpay, "Client", Mock(return_value=client))

    result = payments.get_razorpay()

    assert result is client
    payments.razorpay.Client.assert_called_once_with(
        auth=(payments.RAZORPAY_KEY_ID, payments.RAZORPAY_KEY_SECRET)
    )


@pytest.mark.asyncio
async def test_get_payment_for_booking_returns_payment(monkeypatch):
    """F05-WB-02: User can retrieve their payment for a booking."""
    conn = AsyncMock()

    row = {
        "id": "payment-1",
        "booking_id": BOOKING_ID,
        "total_amount": Decimal("450.00"),
        "booking_status": "confirmed",
    }

    conn.fetchrow.return_value = row

    result = await payments.get_payment_for_booking(
        BOOKING_ID,
        USER,
        conn,
    )

    assert result == row
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_payment_for_booking_returns_404_when_missing():
    """F05-WB-03: Missing payment returns 404."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as error:
        await payments.get_payment_for_booking(
            BOOKING_ID,
            USER,
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "No payment found for this booking"


@pytest.mark.asyncio
async def test_create_order_rejects_missing_booking(checkout):
    """F05-WB-04: Checkout rejects a booking that does not exist."""
    conn, provider = checkout

    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as error:
        await payments.create_order(
            payments.CreateOrderRequest(booking_id=BOOKING_ID),
            USER,
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "Booking not found"
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
async def test_create_order_rejects_non_pending_booking(checkout):
    """F05-WB-05: Checkout rejects a booking that is not pending."""
    conn, provider = checkout

    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = {
        "status": "confirmed",
        "total_amount": Decimal("450.00"),
        "show_id": "show-1",
    }

    with pytest.raises(HTTPException) as error:
        await payments.create_order(
            payments.CreateOrderRequest(booking_id=BOOKING_ID),
            USER,
            conn,
        )

    assert error.value.status_code == 400
    assert "Booking is confirmed" in error.value.detail
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
async def test_create_order_rejects_unaccepted_terms(checkout, monkeypatch):
    """F05-WB-06: Payment cannot start before show terms are accepted."""
    conn, provider = checkout

    monkeypatch.setattr(
        payments,
        "check_terms_acceptance",
        AsyncMock(return_value=False),
    )

    with pytest.raises(HTTPException) as error:
        await payments.create_order(
            payments.CreateOrderRequest(booking_id=BOOKING_ID),
            USER,
            conn,
        )

    assert error.value.status_code == 403
    assert (
        error.value.detail
        == "Show Terms and Conditions must be accepted before initiating payment."
    )
    provider.order.create.assert_not_called()


@pytest.mark.asyncio
async def test_verify_payment_rejects_missing_booking():
    """F05-WB-07: Verification returns 404 for an unknown booking."""
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())
    conn.fetchrow.return_value = None

    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID,
        razorpay_payment_id=PAYMENT_ID,
        razorpay_signature="anything",
    )

    with pytest.raises(HTTPException) as error:
        await payments.verify_payment(
            BOOKING_ID,
            request,
            USER,
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "Booking not found"


@pytest.mark.asyncio
async def test_verify_payment_rejects_other_users_booking():
    """F05-WB-08: A user cannot verify another user's booking."""
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())

    conn.fetchrow.return_value = {
        "user_id": "different-user",
        "status": "pending",
    }

    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID,
        razorpay_payment_id=PAYMENT_ID,
        razorpay_signature="anything",
    )

    with pytest.raises(HTTPException) as error:
        await payments.verify_payment(
            BOOKING_ID,
            request,
            USER,
            conn,
        )

    assert error.value.status_code == 403
    assert error.value.detail == "Not your booking"


@pytest.mark.asyncio
async def test_verify_payment_rejects_mismatched_order():
    """F05-WB-09: Razorpay order must belong to the booking."""
    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())

    conn.fetchrow.return_value = {
        "user_id": USER["id"],
        "status": "pending",
    }
    conn.fetchval.return_value = None

    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID,
        razorpay_payment_id=PAYMENT_ID,
        razorpay_signature="anything",
    )

    with pytest.raises(HTTPException) as error:
        await payments.verify_payment(
            BOOKING_ID,
            request,
            USER,
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == "Payment order does not match booking"


@pytest.mark.asyncio
async def test_verify_payment_rejects_invalid_signature(monkeypatch):
    """F05-WB-10: Invalid Razorpay signatures are rejected."""
    monkeypatch.setattr(
        payments,
        "RAZORPAY_KEY_SECRET",
        "unit-test-signing-key",
    )

    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())

    conn.fetchrow.return_value = {
        "user_id": USER["id"],
        "status": "pending",
    }
    conn.fetchval.return_value = "payment-order-id"

    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID,
        razorpay_payment_id=PAYMENT_ID,
        razorpay_signature="invalid-signature",
    )

    with pytest.raises(HTTPException) as error:
        await payments.verify_payment(
            BOOKING_ID,
            request,
            USER,
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid payment signature"


@pytest.mark.asyncio
async def test_verify_payment_successfully_confirms_booking(monkeypatch):
    """F05-WB-11: Valid first-time payment verification confirms booking."""
    monkeypatch.setattr(
        payments,
        "RAZORPAY_KEY_SECRET",
        "unit-test-signing-key",
    )

    signature = hmac.new(
        b"unit-test-signing-key",
        f"{ORDER_ID}|{PAYMENT_ID}".encode(),
        hashlib.sha256,
    ).hexdigest()

    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())

    conn.fetchrow.return_value = {
        "user_id": USER["id"],
        "status": "pending",
    }

    # First fetchval = payment order exists.
    # Second fetchval = newly inserted payment ID.
    conn.fetchval.side_effect = [
        "payment-order-id",
        "payment-id-1",
    ]

    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID,
        razorpay_payment_id=PAYMENT_ID,
        razorpay_signature=signature,
    )

    result = await payments.verify_payment(
        BOOKING_ID,
        request,
        USER,
        conn,
    )

    assert result["status"] == "success"
    assert result["booking_id"] == BOOKING_ID
    assert result["receipt_number"].startswith("TF-")

    assert conn.execute.await_count == 4
    conn.fetchval.await_count == 2


@pytest.mark.asyncio
async def test_verify_payment_rejects_non_pending_booking(monkeypatch):
    """F05-WB-12: Already non-pending booking cannot be verified again."""
    monkeypatch.setattr(
        payments,
        "RAZORPAY_KEY_SECRET",
        "unit-test-signing-key",
    )

    signature = hmac.new(
        b"unit-test-signing-key",
        f"{ORDER_ID}|{PAYMENT_ID}".encode(),
        hashlib.sha256,
    ).hexdigest()

    conn = AsyncMock()
    conn.transaction = Mock(return_value=AsyncMock())

    conn.fetchrow.return_value = {
        "user_id": USER["id"],
        "status": "cancelled",
    }

    conn.fetchval.return_value = "payment-order-id"

    request = payments.VerifyRequest(
        razorpay_order_id=ORDER_ID,
        razorpay_payment_id=PAYMENT_ID,
        razorpay_signature=signature,
    )

    with pytest.raises(HTTPException) as error:
        await payments.verify_payment(
            BOOKING_ID,
            request,
            USER,
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == "Booking is not in pending state"

@pytest.mark.asyncio
async def test_get_receipt_returns_receipt():
    """F05-WB-13: Owner can retrieve an existing receipt."""
    conn = AsyncMock()

    row = {
        "receipt_number": "TF-F8FCA959-PAY123",
        "total_amount": Decimal("450.00"),
        "user_id": USER["id"],
        "razorpay_payment_id": PAYMENT_ID,
    }

    conn.fetchrow.return_value = row

    result = await payments.get_receipt(
        "TF-F8FCA959-PAY123",
        USER,
        conn,
    )

    assert result == row
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_receipt_returns_404_when_missing():
    """F05-WB-14: Missing receipt returns 404."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as error:
        await payments.get_receipt(
            "missing-receipt",
            USER,
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "Receipt not found"