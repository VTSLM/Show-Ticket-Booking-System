from unittest.mock import AsyncMock, MagicMock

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
ITEM = {"id": "pay_friend", "order_id": "order_demo", "status": "captured", "currency": "INR", "amount": 100}


def test_demo_gateway_refuses_live_keys(monkeypatch):
    monkeypatch.setenv("TRANSFER_DEMO_PAYMENTS", "true")
    monkeypatch.setattr(demo, "RAZORPAY_KEY_ID", "rzp_live_example")
    monkeypatch.setattr(demo, "RAZORPAY_KEY_SECRET", "example")
    assert not demo.enabled()


@pytest.mark.asyncio
@pytest.mark.parametrize("item", [{**ITEM, "status": "authorized"}, {**ITEM, "amount": 200}])
async def test_only_matching_captured_payment_can_accept_transfer(monkeypatch, item):
    gateway = AsyncMock(return_value={"items": [item]})
    monkeypatch.setattr(demo, "gateway", gateway)
    conn = MagicMock()
    assert await demo.reconcile(conn, ROW) == "awaiting_payment"
    conn.transaction.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("expired, payment, target", [(False, "pay_original", "buyer"), (True, "pay_friend", "recipient")])
async def test_refund_target_and_idempotency_follow_transfer_result(monkeypatch, expired, payment, target):
    accept = AsyncMock(side_effect=transfers.TransferError(400, "Expired") if expired else None)
    monkeypatch.setattr(transfers, "respond_to_transfer", accept)
    monkeypatch.setattr(transfers, "_load_for_update", AsyncMock(return_value={
        "to_user_id": "recipient", "from_user_id": "buyer", "booking_id": "booking",
        "event_title": "Hamlet", "recipient_name": "Ravi"}))
    notify = AsyncMock()
    monkeypatch.setattr(transfers, "_notify_transfer", notify)
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=[
        ROW, {**ROW, "recipient_payment_id": ITEM["id"], "refund_target": target, "refund_status": "pending"},
    ])
    conn.execute = AsyncMock()
    gateway = AsyncMock(side_effect=[
        {"items": [ITEM]},
        {"payment_id": payment, "amount": 100, "currency": "INR", "id": "rfnd_demo", "status": "processed"},
    ])
    monkeypatch.setattr(demo, "gateway", gateway)
    assert await demo.reconcile(conn, ROW) == f"{target}_refund_processed"
    accept.assert_awaited_once_with(conn, "recipient", TRANSFER, accept=True, paid_checkout=True)
    assert gateway.await_args.args == ("POST", f"payments/{payment}/refund")
    assert gateway.await_args.kwargs["headers"]["X-Refund-Idempotency"] == f"ticketflow-{TRANSFER}"
    assert conn.execute.await_args.args[1:] == (TRANSFER, "rfnd_demo", "processed")
    # payment messages: the buyer hears about a paid share, the friend about a returned one
    assert notify.await_args.args[2] == ("transfer.payment_returned" if expired else "transfer.payment_received")


@pytest.mark.asyncio
async def test_requested_share_cannot_be_accepted_for_free(monkeypatch):
    conn = MagicMock()
    conn.execute = AsyncMock()
    monkeypatch.setattr(
        transfers, "_load_for_update",
        AsyncMock(return_value={"to_user_id": "friend", "status": "pending", "requested_share_paise": 100}),
    )
    with pytest.raises(transfers.TransferError, match="demo checkout"):
        await transfers.respond_to_transfer(conn, "friend", TRANSFER, accept=True)


@pytest.mark.asyncio
async def test_free_transfer_cannot_open_paid_checkout(monkeypatch):
    conn = MagicMock()
    monkeypatch.setattr(demo, "enabled", lambda: True)
    monkeypatch.setattr(
        transfers, "_load_for_update",
        AsyncMock(return_value={"to_user_id": "friend", "status": "pending", "requested_share_paise": None}),
    )
    gateway = AsyncMock()
    monkeypatch.setattr(demo, "gateway", gateway)
    with pytest.raises(transfers.TransferError, match="sender did not request"):
        await demo.open_checkout(conn, TRANSFER, "friend")
    gateway.assert_not_awaited()


@pytest.mark.asyncio
async def test_demo_payment_enabled_gateway_checkout_and_reconcile_pending(monkeypatch):
    from contextlib import asynccontextmanager
    from unittest.mock import patch
    import httpx

    monkeypatch.setenv("TRANSFER_DEMO_PAYMENTS", "true")
    monkeypatch.setattr(demo, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(demo, "RAZORPAY_KEY_SECRET", "sec")
    assert demo.enabled() is True
    assert demo.payment_id_valid("pay_abc123") is True
    assert demo.payment_id_valid("invalid") is False

    monkeypatch.setenv("TRANSFER_DEMO_PAYMENTS", "false")
    assert demo.enabled() is False
    with pytest.raises(transfers.TransferError) as exc_off:
        await demo.gateway("GET", "payments/p1")
    assert exc_off.value.status_code == 404

    monkeypatch.setenv("TRANSFER_DEMO_PAYMENTS", "true")
    resp_ok = MagicMock(status_code=200)
    resp_ok.raise_for_status = MagicMock()
    resp_ok.json.return_value = {"id": "order_1"}
    client_ok = MagicMock()
    client_ok.request = AsyncMock(return_value=resp_ok)
    cm_ok = MagicMock()
    cm_ok.__aenter__ = AsyncMock(return_value=client_ok)
    cm_ok.__aexit__ = AsyncMock(return_value=False)
    with patch("services.transfer_demo_payments.httpx.AsyncClient", return_value=cm_ok):
        assert await demo.gateway("GET", "orders/o1") == {"id": "order_1"}

    client_err = MagicMock()
    client_err.request = AsyncMock(side_effect=httpx.RequestError("net"))
    cm_err = MagicMock()
    cm_err.__aenter__ = AsyncMock(return_value=client_err)
    cm_err.__aexit__ = AsyncMock(return_value=False)
    with patch("services.transfer_demo_payments.httpx.AsyncClient", return_value=cm_err):
        with pytest.raises(transfers.TransferError) as exc_502:
            await demo.gateway("GET", "orders/o1")
    assert exc_502.value.status_code == 502

    # open_checkout happy path (new order) + existing order + amount mismatch
    conn = MagicMock()

    @asynccontextmanager
    async def _tx():
        yield

    conn.transaction = _tx
    conn.execute = AsyncMock()
    monkeypatch.setattr(
        transfers, "_load_for_update",
        AsyncMock(return_value={
            "to_user_id": "friend", "status": "pending", "requested_share_paise": 500,
            "ticket_used": False, "ticket_status": "valid", "booking_status": "confirmed",
        }),
    )
    conn.fetchval = AsyncMock(return_value=True)
    conn.fetchrow = AsyncMock(return_value=None)
    monkeypatch.setattr(
        transfers, "quote_demo_share",
        AsyncMock(return_value={"transaction_id": "pay_orig", "amount": 500, "captured_paise": 1000}),
    )
    gw = AsyncMock(side_effect=[
        {"id": "pay_orig", "status": "captured", "currency": "INR", "amount": 1000, "amount_refunded": 0},
        {"id": "order_new123", "amount": 500, "currency": "INR"},
    ])
    monkeypatch.setattr(demo, "gateway", gw)
    co = await demo.open_checkout(conn, TRANSFER, "friend")
    assert co == {"order_id": "order_new123", "amount": 500, "currency": "INR", "key_id": "rzp_test_key"}

    # existing order shortcut
    conn.fetchrow = AsyncMock(return_value={"razorpay_order_id": "order_cached", "amount_paise": 500})
    co2 = await demo.open_checkout(conn, TRANSFER, "friend")
    assert co2["order_id"] == "order_cached"

    # reconcile_pending handles TransferError gracefully
    conn.fetch = AsyncMock(return_value=[ROW])
    monkeypatch.setattr(demo, "reconcile", AsyncMock(side_effect=transfers.TransferError(502, "retry")))
    conn.execute.reset_mock()
    await demo.reconcile_pending(conn)
    assert conn.execute.await_count == 1
