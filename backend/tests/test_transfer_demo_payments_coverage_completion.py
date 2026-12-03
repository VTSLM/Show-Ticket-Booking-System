from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from services import ticket_transfer as transfers
from services import transfer_demo_payments as demo


TRANSFER = "d8a19e80-1ba8-4d1c-b10d-67432efe34e2"
ROW = {
    "transfer_id": TRANSFER,
    "razorpay_order_id": "order_demo",
    "amount_paise": 100,
    "original_payment_id": "pay_original",
    "recipient_payment_id": None,
    "refund_target": None,
    "refund_id": None,
    "refund_status": None,
}
ITEM = {
    "id": "pay_friend",
    "order_id": "order_demo",
    "status": "captured",
    "currency": "INR",
    "amount": 100,
}


class _FakeResponse:
    def __init__(self, payload, error=None):
        self._payload = payload
        self._error = error

    def raise_for_status(self):
        if self._error:
            raise self._error

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        return self.response


def _enabled(monkeypatch):
    monkeypatch.setattr(demo, "RAZORPAY_KEY_ID", "rzp_test_demo")
    monkeypatch.setattr(demo, "RAZORPAY_KEY_SECRET", "secret")
    monkeypatch.setenv("TRANSFER_DEMO_PAYMENTS", "true")


def _valid_transfer():
    return {
        "to_user_id": "friend",
        "from_user_id": "buyer",
        "booking_id": "booking",
        "event_title": "Hamlet",
        "recipient_name": "Ravi",
        "requested_share_paise": 100,
        "status": "pending",
        "ticket_used": False,
        "ticket_status": "available",
        "booking_status": "confirmed",
    }


def _conn():
    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=True)
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    return conn


def test_enabled_allows_test_mode(monkeypatch):
    _enabled(monkeypatch)
    assert demo.enabled() is True


@pytest.mark.parametrize(
    "env, key_id, secret",
    [
        ("false", "rzp_test_demo", "secret"),
        ("true", "rzp_live_demo", "secret"),
        ("true", "rzp_test_demo", ""),
    ],
)
def test_enabled_rejects_disabled_or_non_test_configuration(monkeypatch, env, key_id, secret):
    monkeypatch.setenv("TRANSFER_DEMO_PAYMENTS", env)
    monkeypatch.setattr(demo, "RAZORPAY_KEY_ID", key_id)
    monkeypatch.setattr(demo, "RAZORPAY_KEY_SECRET", secret)
    assert demo.enabled() is False


@pytest.mark.parametrize("value", ["pay_ABC123", "pay_0", None, "", "order_ABC", 123])
def test_payment_id_valid(value):
    expected = isinstance(value, str) and value.startswith("pay_") and value[4:].isalnum()
    assert demo.payment_id_valid(value) is expected


@pytest.mark.asyncio
async def test_gateway_rejects_when_demo_payments_disabled(monkeypatch):
    monkeypatch.setattr(demo, "enabled", lambda: False)
    with pytest.raises(transfers.TransferError, match="unavailable"):
        await demo.gateway("GET", "payments/x")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response, error",
    [
        ({"id": "pay_x"}, None),
        (["not", "a", "dict"], None),
        ({}, httpx.HTTPStatusError("bad", request=MagicMock(), response=MagicMock())),
        ({}, ValueError("bad json")),
    ],
)
async def test_gateway_success_and_http_or_json_failures(monkeypatch, response, error):
    _enabled(monkeypatch)
    fake = _FakeClient(_FakeResponse(response, error))
    monkeypatch.setattr(demo.httpx, "AsyncClient", lambda **kwargs: fake)

    if error is None and isinstance(response, dict):
        assert await demo.gateway("GET", "payments/x", params={"a": 1}) == response
        assert fake.calls[0][0:2] == ("GET", "payments/x")
    else:
        with pytest.raises(transfers.TransferError, match="could not confirm"):
            await demo.gateway("GET", "payments/x")


@pytest.mark.asyncio
async def test_open_checkout_rejects_when_disabled(monkeypatch):
    monkeypatch.setattr(demo, "enabled", lambda: False)
    with pytest.raises(transfers.TransferError, match="unavailable"):
        await demo.open_checkout(MagicMock(), TRANSFER, "friend")


@pytest.mark.asyncio
async def test_open_checkout_rejects_missing_transfer_and_wrong_user(monkeypatch):
    _enabled(monkeypatch)
    conn = _conn()
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=None))
    with pytest.raises(transfers.TransferError, match="Transfer not found"):
        await demo.open_checkout(conn, TRANSFER, "friend")

    monkeypatch.setattr(
        transfers,
        "_load_for_update",
        AsyncMock(return_value={**_valid_transfer(), "to_user_id": "someone_else"}),
    )
    with pytest.raises(transfers.TransferError, match="Transfer not found"):
        await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_open_checkout_rejects_free_transfer_and_invalid_statuses(monkeypatch):
    _enabled(monkeypatch)
    conn = _conn()

    base = _valid_transfer()
    for bad in [
        {**base, "requested_share_paise": 0},
        {**base, "status": "accepted"},
        {**base, "ticket_used": True},
        {**base, "ticket_status": "cancelled"},
        {**base, "ticket_status": "used"},
        {**base, "booking_status": "pending"},
    ]:
        monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=bad))
        with pytest.raises(transfers.TransferError):
            await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_open_checkout_rejects_expired_transfer(monkeypatch):
    _enabled(monkeypatch)
    conn = _conn()
    conn.fetchval = AsyncMock(return_value=False)
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=_valid_transfer()))
    with pytest.raises(transfers.TransferError, match="expired"):
        await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_open_checkout_returns_existing_order(monkeypatch):
    _enabled(monkeypatch)
    conn = _conn()
    existing = {"razorpay_order_id": "order_existing", "amount_paise": 250}
    conn.fetchrow = AsyncMock(return_value=existing)
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=_valid_transfer()))
    gateway = AsyncMock()
    monkeypatch.setattr(demo, "gateway", gateway)

    result = await demo.open_checkout(conn, TRANSFER, "friend")

    assert result == {
        "order_id": "order_existing",
        "amount": 250,
        "currency": "INR",
        "key_id": "rzp_test_demo",
    }
    gateway.assert_not_awaited()


@pytest.mark.asyncio
async def test_open_checkout_rejects_changed_quote(monkeypatch):
    _enabled(monkeypatch)
    conn = _conn()
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=_valid_transfer()))
    monkeypatch.setattr(
        transfers,
        "quote_demo_share",
        AsyncMock(return_value={"transaction_id": "pay_original", "amount": 99, "captured_paise": 100}),
    )
    with pytest.raises(transfers.TransferError, match="booking amount changed"):
        await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "original",
    [
        {"id": "wrong", "status": "captured", "currency": "INR", "amount": 100, "amount_refunded": 0},
        {"id": "pay_original", "status": "authorized", "currency": "INR", "amount": 100, "amount_refunded": 0},
        {"id": "pay_original", "status": "captured", "currency": "USD", "amount": 100, "amount_refunded": 0},
        {"id": "pay_original", "status": "captured", "currency": "INR", "amount": 99, "amount_refunded": 0},
        {"id": "pay_original", "status": "captured", "currency": "INR", "amount": 100, "amount_refunded": "0"},
        {"id": "pay_original", "status": "captured", "currency": "INR", "amount": 100, "amount_refunded": 100},
    ],
)
async def test_open_checkout_rejects_unusable_original_payment(monkeypatch, original):
    _enabled(monkeypatch)
    conn = _conn()
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=_valid_transfer()))
    monkeypatch.setattr(
        transfers,
        "quote_demo_share",
        AsyncMock(return_value={"transaction_id": "pay_original", "amount": 100, "captured_paise": 100}),
    )
    monkeypatch.setattr(demo, "gateway", AsyncMock(return_value=original))

    with pytest.raises(transfers.TransferError, match="cannot cover"):
        await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "order",
    [
        {"id": None, "amount": 100, "currency": "INR"},
        {"id": "bad_order", "amount": 100, "currency": "INR"},
        {"id": "order_demo", "amount": 99, "currency": "INR"},
        {"id": "order_demo", "amount": 100, "currency": "USD"},
    ],
)
async def test_open_checkout_rejects_invalid_gateway_order(monkeypatch, order):
    _enabled(monkeypatch)
    conn = _conn()
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=_valid_transfer()))
    monkeypatch.setattr(
        transfers,
        "quote_demo_share",
        AsyncMock(return_value={"transaction_id": "pay_original", "amount": 100, "captured_paise": 100}),
    )
    monkeypatch.setattr(
        demo,
        "gateway",
        AsyncMock(
            side_effect=[
                {"id": "pay_original", "status": "captured", "currency": "INR", "amount": 100, "amount_refunded": 0},
                order,
            ],
        ),
    )

    with pytest.raises(transfers.TransferError, match="invalid test order"):
        await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_open_checkout_creates_new_order_and_persists_it(monkeypatch):
    _enabled(monkeypatch)
    conn = _conn()
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=_valid_transfer()))
    monkeypatch.setattr(
        transfers,
        "quote_demo_share",
        AsyncMock(return_value={"transaction_id": "pay_original", "amount": 100, "captured_paise": 100}),
    )
    gateway = AsyncMock(
        side_effect=[
            {"id": "pay_original", "status": "captured", "currency": "INR", "amount": 100, "amount_refunded": 0},
            {"id": "order_demo", "amount": 100, "currency": "INR"},
        ]
    )
    monkeypatch.setattr(demo, "gateway", gateway)

    result = await demo.open_checkout(conn, TRANSFER, "friend")

    assert result == {
        "order_id": "order_demo",
        "amount": 100,
        "currency": "INR",
        "key_id": "rzp_test_demo",
    }
    assert conn.execute.await_count == 1
    assert conn.execute.await_args.args[1:] == (TRANSFER, "order_demo", "pay_original", 100)


@pytest.mark.asyncio
async def test_reconcile_awaits_payment_when_no_matching_payment(monkeypatch):
    gateway = AsyncMock(return_value={"items": [ITEM | {"id": "bad_id"}]})
    monkeypatch.setattr(demo, "gateway", gateway)
    conn = MagicMock()

    assert await demo.reconcile(conn, ROW) == "awaiting_payment"
    conn.transaction.assert_not_called()


@pytest.mark.asyncio
async def test_reconcile_success_accepts_transfer_and_refunds_original(monkeypatch):
    tr = {
        "to_user_id": "recipient",
        "from_user_id": "buyer",
        "booking_id": "booking",
        "event_title": "Hamlet",
        "recipient_name": "Ravi",
    }
    accept = AsyncMock()
    notify = AsyncMock()
    monkeypatch.setattr(transfers, "respond_to_transfer", accept)
    monkeypatch.setattr(transfers, "_notify_transfer", notify)
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value=tr))

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {**ROW, "recipient_payment_id": None},
            {**ROW, "recipient_payment_id": "pay_friend", "refund_target": "buyer", "refund_status": "pending"},
        ]
    )
    conn.execute = AsyncMock()
    gateway_calls = []

    async def gateway(method, path, **kwargs):
        gateway_calls.append((method, path, kwargs))
        if method == "GET" and path == "orders/order_demo/payments":
            return {"items": [ITEM]}
        assert method == "POST"
        assert path == "payments/pay_original/refund"
        return {
            "payment_id": "pay_original",
            "amount": 100,
            "currency": "INR",
            "id": "rfnd_demo",
            "status": "processed",
        }

    monkeypatch.setattr(demo, "gateway", gateway)

    assert await demo.reconcile(conn, ROW) == "buyer_refund_processed"
    accept.assert_awaited_once_with(conn, "recipient", TRANSFER, accept=True, paid_checkout=True)
    assert notify.await_args.args[2] == "transfer.payment_received"
    assert gateway_calls[1][0:2] == ("POST", "payments/pay_original/refund")
    assert conn.execute.await_args.args[1:] == (TRANSFER, "rfnd_demo", "processed")


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [400, 404, 409])
async def test_reconcile_allowed_transfer_error_returns_payment_to_recipient(monkeypatch, status_code):
    tr = {
        "to_user_id": "recipient",
        "from_user_id": "buyer",
        "booking_id": "booking",
        "event_title": "Hamlet",
        "recipient_name": "Ravi",
    }
    monkeypatch.setattr(
        transfers,
        "_load_for_update",
        AsyncMock(return_value=tr),
    )
    monkeypatch.setattr(
        transfers,
        "respond_to_transfer",
        AsyncMock(side_effect=transfers.TransferError(status_code, "won")),
    )
    notify = AsyncMock()
    monkeypatch.setattr(transfers, "_notify_transfer", notify)

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {**ROW, "recipient_payment_id": None},
            {**ROW, "recipient_payment_id": "pay_friend", "refund_target": "recipient", "refund_status": "pending"},
        ]
    )
    conn.execute = AsyncMock()
    async def gateway(method, path, **kwargs):
        if method == "GET" and path == "orders/order_demo/payments":
            return {"items": [ITEM]}
        assert method == "POST"
        assert path == "payments/pay_friend/refund"
        return {
            "payment_id": "pay_friend",
            "amount": 100,
            "currency": "INR",
            "id": "rfnd_return",
            "status": "processed",
        }

    monkeypatch.setattr(demo, "gateway", gateway)

    assert await demo.reconcile(conn, ROW) == "recipient_refund_processed"
    assert notify.await_args.args[2] == "transfer.payment_returned"


@pytest.mark.asyncio
async def test_reconcile_matching_payment_but_already_recorded_skips_accept(monkeypatch):
    # The payment is found, but another worker has already recorded the
    # recipient payment while this transaction was waiting for the lock.
    # This exercises the false branch of the second recipient_payment_id check.
    row = {
        **ROW,
        "recipient_payment_id": None,
    }

    tr = {
        "to_user_id": "recipient",
        "from_user_id": "buyer",
        "booking_id": "booking",
        "event_title": "Hamlet",
        "recipient_name": "Ravi",
    }
    monkeypatch.setattr(
        transfers,
        "_load_for_update",
        AsyncMock(return_value=tr),
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            **ROW,
            "recipient_payment_id": "pay_friend",
            "refund_target": "recipient",
            "refund_status": "processed",
        }
    )

    respond = AsyncMock()
    monkeypatch.setattr(transfers, "respond_to_transfer", respond)

    async def gateway(method, path, **kwargs):
        assert method == "GET"
        assert path == "orders/order_demo/payments"
        return {"items": [ITEM]}

    monkeypatch.setattr(demo, "gateway", gateway)

    assert await demo.reconcile(conn, row) == "recipient_refund_processed"
    respond.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_unexpected_transfer_error_is_reraised(monkeypatch):
    monkeypatch.setattr(
        transfers,
        "_load_for_update",
        AsyncMock(return_value={"to_user_id": "recipient"}),
    )
    monkeypatch.setattr(
        transfers,
        "respond_to_transfer",
        AsyncMock(side_effect=transfers.TransferError(500, "server error")),
    )
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=[{**ROW, "recipient_payment_id": None}, {**ROW, "recipient_payment_id": None}])
    monkeypatch.setattr(demo, "gateway", AsyncMock(return_value={"items": [ITEM]}))

    with pytest.raises(transfers.TransferError) as exc:
        await demo.reconcile(conn, ROW)
    assert exc.value.status_code == 500


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refund_status, expected",
    [
        ("processed", "buyer_refund_processed"),
        ("failed", "recipient_refund_failed"),
    ],
)
async def test_reconcile_returns_terminal_refund_status_without_gateway(monkeypatch, refund_status, expected):
    row = {**ROW, "recipient_payment_id": "pay_friend", "refund_target": "buyer" if refund_status == "processed" else "recipient", "refund_status": refund_status}
    gateway = AsyncMock()
    monkeypatch.setattr(demo, "gateway", gateway)
    assert await demo.reconcile(MagicMock(), row) == expected
    gateway.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_gets_existing_refund_and_accepts_valid_response(monkeypatch):
    row = {
        **ROW,
        "recipient_payment_id": "pay_friend",
        "refund_target": "buyer",
        "refund_id": "rfnd_existing",
        "refund_status": "pending",
    }
    conn = MagicMock()
    conn.execute = AsyncMock()
    gateway = AsyncMock(
        return_value={
            "payment_id": "pay_original",
            "amount": 100,
            "currency": "INR",
            "id": "rfnd_existing",
            "status": "pending",
        }
    )
    monkeypatch.setattr(demo, "gateway", gateway)

    assert await demo.reconcile(conn, row) == "buyer_refund_pending"
    gateway.assert_awaited_once_with("GET", "payments/pay_original/refunds/rfnd_existing")
    conn.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_post_refund_uses_recipient_payment_for_recipient_target(monkeypatch):
    row = {
        **ROW,
        "recipient_payment_id": "pay_friend",
        "refund_target": "recipient",
        "refund_id": None,
        "refund_status": "pending",
    }
    conn = MagicMock()
    conn.execute = AsyncMock()
    gateway = AsyncMock(
        return_value={
            "payment_id": "pay_friend",
            "amount": 100,
            "currency": "INR",
            "id": "rfnd_new",
            "status": "pending",
        }
    )
    monkeypatch.setattr(demo, "gateway", gateway)

    assert await demo.reconcile(conn, row) == "recipient_refund_pending"
    assert gateway.await_args.args == ("POST", "payments/pay_friend/refund")
    assert gateway.await_args.kwargs["headers"]["X-Refund-Idempotency"] == f"ticketflow-{TRANSFER}"
    assert gateway.await_args.kwargs["json"]["amount"] == 100


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refund",
    [
        {"payment_id": "wrong", "amount": 100, "currency": "INR", "id": "rfnd_x", "status": "pending"},
        {"payment_id": "pay_original", "amount": 99, "currency": "INR", "id": "rfnd_x", "status": "pending"},
        {"payment_id": "pay_original", "amount": 100, "currency": "USD", "id": "rfnd_x", "status": "pending"},
        {"payment_id": "pay_original", "amount": 100, "currency": "INR", "id": None, "status": "pending"},
        {"payment_id": "pay_original", "amount": 100, "currency": "INR", "id": "bad", "status": "pending"},
        {"payment_id": "pay_original", "amount": 100, "currency": "INR", "id": "rfnd_x", "status": "unknown"},
    ],
)
async def test_reconcile_rejects_unverified_refund(monkeypatch, refund):
    row = {**ROW, "recipient_payment_id": "pay_friend", "refund_target": "buyer", "refund_status": "pending"}
    monkeypatch.setattr(demo, "gateway", AsyncMock(return_value=refund))
    with pytest.raises(transfers.TransferError, match="unverified refund"):
        await demo.reconcile(MagicMock(), row)


@pytest.mark.asyncio
async def test_reconcile_rejects_mismatched_existing_refund_id(monkeypatch):
    row = {
        **ROW,
        "recipient_payment_id": "pay_friend",
        "refund_target": "buyer",
        "refund_id": "rfnd_old",
        "refund_status": "pending",
    }
    monkeypatch.setattr(
        demo,
        "gateway",
        AsyncMock(
            return_value={
                "payment_id": "pay_original",
                "amount": 100,
                "currency": "INR",
                "id": "rfnd_new",
                "status": "processed",
            }
        ),
    )
    with pytest.raises(transfers.TransferError, match="unverified refund"):
        await demo.reconcile(MagicMock(), row)


@pytest.mark.asyncio
async def test_reconcile_pending_disabled_returns_immediately(monkeypatch):
    monkeypatch.setattr(demo, "enabled", lambda: False)
    conn = MagicMock()
    conn.fetch = AsyncMock()
    await demo.reconcile_pending(conn)
    conn.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconcile_pending_updates_rows_and_retries_transfer_errors(monkeypatch):
    _enabled(monkeypatch)
    row1 = {**ROW, "transfer_id": TRANSFER}
    row2 = {**ROW, "transfer_id": "9a8e2f7b-2d67-4d38-9b9a-6b0f7f0f1234"}
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[row1, row2])
    conn.execute = AsyncMock()

    reconcile = AsyncMock(side_effect=[None, transfers.TransferError(409, "retry")])
    monkeypatch.setattr(demo, "reconcile", reconcile)
    warning = MagicMock()
    monkeypatch.setattr(demo.logger, "warning", warning)

    await demo.reconcile_pending(conn)

    assert conn.execute.await_count == 2
    assert conn.execute.await_args_list[0].args == (
        "UPDATE transfer_demo_payments SET checked_at = now() WHERE transfer_id = $1::uuid",
        TRANSFER,
    )
    assert conn.execute.await_args_list[1].args[1] == row2["transfer_id"]
    assert reconcile.await_count == 2
    warning.assert_called_once()
    assert row2["transfer_id"] in warning.call_args.args[-1]


@pytest.mark.asyncio
async def test_reconcile_pending_handles_empty_queue(monkeypatch):
    _enabled(monkeypatch)
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    await demo.reconcile_pending(conn)
    conn.fetch.assert_awaited_once()
    conn.execute.assert_not_called()
