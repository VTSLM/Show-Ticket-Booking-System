"""Bulk coverage completion for payment/recovery/transfer modules.

These tests intentionally exercise branch-level service and router logic with
mocked database/gateway boundaries. They do not contact Razorpay or a real DB.
"""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from services import booking_payments, payment_recovery, payment_gateway
from services import payment_audit, payment_availability
from services import transfer_demo_payments, transfer_notifier, transfer_reimbursement
from services.booking_payments import GatewayPayment
from services.payment_gateway import GatewayUnavailable
from services.ticket_transfer import TransferError
from routers import payment_admin, payments, ticket_transfers


BOOKING = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"
USER = "270baccb-3b2a-45ae-a3ad-75aa64426d66"
SHOW = "11111111-1111-1111-1111-111111111111"
ORDER = "order_checkout"
PAYMENT = "pay_checkout"


def tx_conn():
    conn = MagicMock()
    conn.transaction = MagicMock(return_value=AsyncMock())
    conn.fetch = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()
    return conn


def order_row(**overrides):
    row = {
        "order_row_id": "po-1",
        "order_status": "created",
        "order_amount": 49,
        "currency": "INR",
        "razorpay_order_id": ORDER,
        "booking_id": BOOKING,
        "booking_status": "pending",
        "user_id": USER,
        "show_id": SHOW,
        "total_amount": 49,
        "show_open": True,
        "due": False,
    }
    row.update(overrides)
    return row


# ---------------------------------------------------------------------------
# booking_payments.py
# ---------------------------------------------------------------------------


def test_gateway_payment_validation():
    raw = {
        "order_id": ORDER,
        "id": PAYMENT,
        "amount": 4900,
        "currency": "INR",
        "status": "captured",
    }
    assert GatewayPayment.from_entity(raw) == GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured")
    bad_cases = [
        {**raw, "order_id": "bad"},
        {**raw, "id": "bad"},
        {**raw, "amount": True},
        {**raw, "amount": 0},
        {**raw, "amount": 10**11},
        {**raw, "currency": "inr"},
        {**raw, "status": "unknown"},
    ]
    for bad in bad_cases:
        assert GatewayPayment.from_entity(bad) is None


@pytest.mark.asyncio
async def test_reserve_checkout_no_inventory():
    conn = tx_conn()
    conn.fetch.return_value = []
    conn.fetchval.return_value = False
    with pytest.raises(HTTPException) as exc:
        await booking_payments.reserve_checkout_seats(conn, BOOKING, USER)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_reserve_checkout_standing_only():
    conn = tx_conn()
    conn.fetch.return_value = []
    conn.fetchval.return_value = True
    await booking_payments.reserve_checkout_seats(conn, BOOKING, USER)
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_reserve_checkout_rejects_conflicting_seat():
    conn = tx_conn()
    conn.fetch.return_value = [
        {"id": "s1", "payment_booking_id": "other", "held": True},
        {"id": "s2", "payment_booking_id": None, "held": False},
    ]
    with pytest.raises(HTTPException) as exc:
        await booking_payments.reserve_checkout_seats(conn, BOOKING, USER)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_reserve_checkout_marks_held_seats():
    conn = tx_conn()
    conn.fetch.return_value = [
        {"id": "s1", "payment_booking_id": None, "held": True},
        {"id": "s2", "payment_booking_id": BOOKING, "held": True},
    ]
    await booking_payments.reserve_checkout_seats(conn, BOOKING, USER)
    assert conn.execute.await_count == 1
    assert conn.execute.await_args.args[2] == ["s1", "s2"]


@pytest.mark.asyncio
async def test_finalize_capture_confirmed_when_receipt_exists():
    conn = tx_conn()
    conn.fetchval.return_value = "TF-EXISTING"
    payment = GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured")
    result = await booking_payments.finalize_capture(conn, order_row(), payment)
    assert result == "confirmed"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payment,order,reason",
    [
        (GatewayPayment(ORDER, PAYMENT, 4800, "INR", "captured"), order_row(), "amount_or_currency_mismatch"),
        (GatewayPayment(ORDER, PAYMENT, 4900, "USD", "captured"), order_row(), "amount_or_currency_mismatch"),
        (
            GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured"),
            order_row(booking_status="confirmed"),
            "booking_unavailable",
        ),
        (GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured"), order_row(show_open=False), "booking_unavailable"),
    ],
)
async def test_finalize_capture_records_exception_branches(payment, order, reason):
    conn = tx_conn()
    conn.fetchval.return_value = None
    await booking_payments.finalize_capture(conn, order, payment)
    assert any(reason in str(call.args) for call in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_finalize_capture_seat_hold_lost():
    conn = tx_conn()
    conn.fetchval.side_effect = [None, None]
    conn.fetch.side_effect = [[{"id": "s1", "payment_booking_id": "other", "held": True}]]
    await booking_payments.finalize_capture(conn, order_row(), GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured"))
    assert any("seat_hold_lost" in str(c.args) for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_finalize_capture_inventory_unavailable():
    conn = tx_conn()
    conn.fetchval.side_effect = [None, False, None]
    conn.fetch.return_value = []
    await booking_payments.finalize_capture(conn, order_row(), GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured"))
    assert any("inventory_unavailable" in str(c.args) for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_finalize_capture_success_with_seats():
    conn = tx_conn()
    conn.fetchval.side_effect = [None, "payment-row-id"]
    conn.fetch.return_value = [{"id": "s1", "payment_booking_id": BOOKING, "held": True}]
    result = await booking_payments.finalize_capture(
        conn, order_row(), GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured")
    )
    assert result == "confirmed"
    assert conn.execute.await_count >= 5


@pytest.mark.asyncio
async def test_finalize_capture_success_standing_only():
    conn = tx_conn()
    conn.fetchval.side_effect = [None, True, "payment-row-id"]
    conn.fetch.return_value = []
    result = await booking_payments.finalize_capture(
        conn, order_row(), GatewayPayment(ORDER, PAYMENT, 4900, "INR", "captured")
    )
    assert result == "confirmed"


@pytest.mark.asyncio
async def test_release_booking_noop_when_already_expired():
    conn = tx_conn()
    conn.fetchval.return_value = None
    await booking_payments.release_booking(conn, BOOKING, SHOW)
    conn.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_release_booking_releases_seats_and_notifies():
    conn = tx_conn()
    conn.fetchval.return_value = BOOKING
    conn.fetch.return_value = [{"id": "s1"}, {"id": "s2"}]
    await booking_payments.release_booking(conn, BOOKING, SHOW)
    assert conn.execute.await_count == 3


# ---------------------------------------------------------------------------
# payment_gateway.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_gateway_requires_test_credentials(monkeypatch):
    monkeypatch.setattr(payment_gateway, "RAZORPAY_KEY_ID", "rzp_live_key")
    monkeypatch.setattr(payment_gateway, "RAZORPAY_KEY_SECRET", "")
    with pytest.raises(GatewayUnavailable):
        await payment_gateway.fetch_order_payments(ORDER)


@pytest.mark.asyncio
async def test_payment_gateway_success(monkeypatch):
    monkeypatch.setattr(payment_gateway, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(payment_gateway, "RAZORPAY_KEY_SECRET", "secret")
    response = MagicMock(status_code=200)
    response.json.return_value = {"items": [{"order_id": ORDER, "id": PAYMENT}]}
    response.raise_for_status.return_value = None
    client = MagicMock()
    client.get = AsyncMock(return_value=response)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    with patch("services.payment_gateway.httpx.AsyncClient", return_value=cm):
        result = await payment_gateway.fetch_order_payments(ORDER)
    assert result == [{"order_id": ORDER, "id": PAYMENT}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"items": [{"order_id": "other", "id": PAYMENT}]},
        {"items": [{"order_id": ORDER, "id": PAYMENT}] * 100},
        {"bad": []},
    ],
)
async def test_payment_gateway_rejects_invalid_payload(monkeypatch, payload):
    monkeypatch.setattr(payment_gateway, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(payment_gateway, "RAZORPAY_KEY_SECRET", "secret")
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    client = MagicMock()
    client.get = AsyncMock(return_value=response)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    with patch("services.payment_gateway.httpx.AsyncClient", return_value=cm):
        with pytest.raises(GatewayUnavailable):
            await payment_gateway.fetch_order_payments(ORDER)


# ---------------------------------------------------------------------------
# payment_recovery.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_process_webhook_no_row():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    assert await payment_recovery.process_webhook(conn) is False


@pytest.mark.asyncio
async def test_process_webhook_captured():
    conn = tx_conn()
    conn.fetchrow.side_effect = [
        {
            "event_id": "e1",
            "razorpay_order_id": ORDER,
            "event_type": "payment.captured",
            "razorpay_payment_id": PAYMENT,
            "amount_paise": 4900,
            "currency": "INR",
            "attempts": 0,
        },
        order_row(),
    ]
    conn.execute.return_value = None
    monkey = AsyncMock(return_value="confirmed")
    with patch("services.payment_recovery.finalize_capture", monkey):
        assert await payment_recovery.process_webhook(conn) is True
    monkey.assert_awaited_once()


@pytest.mark.asyncio
async def test_process_webhook_failed_event():
    conn = tx_conn()
    conn.fetchrow.side_effect = [
        {
            "event_id": "e2",
            "razorpay_order_id": ORDER,
            "event_type": "payment.failed",
            "razorpay_payment_id": PAYMENT,
            "amount_paise": 4900,
            "currency": "INR",
            "attempts": 0,
        },
        order_row(),
    ]
    assert await payment_recovery.process_webhook(conn) is True
    assert any("next_recovery_at" in str(c.args[0]) for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_process_webhook_unknown_order_retries_when_attempts_low():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "event_id": "e3",
        "razorpay_order_id": ORDER,
        "event_type": "payment.captured",
        "razorpay_payment_id": PAYMENT,
        "amount_paise": 4900,
        "currency": "INR",
        "attempts": 2,
    }
    with (
        patch("services.payment_recovery.get_locked_order", AsyncMock(return_value=None)),
        patch("services.payment_recovery._retry_webhook", AsyncMock()) as retry,
    ):
        assert await payment_recovery.process_webhook(conn) is True
        retry.assert_awaited_once()


@pytest.mark.asyncio
async def test_process_webhook_exception_retries():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "event_id": "e4",
        "razorpay_order_id": ORDER,
        "event_type": "payment.captured",
        "razorpay_payment_id": PAYMENT,
        "amount_paise": 4900,
        "currency": "INR",
        "attempts": 1,
    }
    with (
        patch("services.payment_recovery.get_locked_order", AsyncMock(side_effect=RuntimeError("db"))),
        patch("services.payment_recovery._retry_webhook", AsyncMock()) as retry,
    ):
        assert await payment_recovery.process_webhook(conn) is True
        retry.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("attempts,expected", [(0, 5), (1, 10), (6, 300), (20, 300)])
async def test_retry_seconds_bounds(attempts, expected):
    assert payment_recovery._retry_seconds(attempts) == expected


@pytest.mark.asyncio
async def test_check_order_gateway_failure():
    conn = tx_conn()
    with patch("services.payment_recovery.fetch_order_payments", AsyncMock(side_effect=GatewayUnavailable)):
        with pytest.raises(GatewayUnavailable):
            await payment_recovery.check_order(conn, ORDER)


@pytest.mark.asyncio
async def test_check_order_missing_order():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    with patch("services.payment_recovery.fetch_order_payments", AsyncMock(return_value=[])):
        assert await payment_recovery.check_order(conn, ORDER) is None


@pytest.mark.asyncio
async def test_check_order_capture_finalizes():
    conn = tx_conn()
    conn.fetchrow.side_effect = [order_row(), order_row()]
    with (
        patch(
            "services.payment_recovery.fetch_order_payments",
            AsyncMock(
                return_value=[
                    {"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "captured"}
                ]
            ),
        ),
        patch("services.payment_recovery.finalize_capture", AsyncMock(return_value="confirmed")) as fin,
    ):
        await payment_recovery.check_order(conn, ORDER)
    fin.assert_awaited_once()


@pytest.mark.asyncio
async def test_check_order_authorized_moves_to_verification_pending():
    conn = tx_conn()
    conn.fetchrow.return_value = order_row()
    with patch(
        "services.payment_recovery.fetch_order_payments",
        AsyncMock(
            return_value=[{"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "authorized"}]
        ),
    ):
        await payment_recovery.check_order(conn, ORDER)
    assert any("verification_pending" in str(c.args[0]) for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_check_order_inactive_order_returns():
    conn = tx_conn()
    conn.fetchrow.return_value = order_row(order_status="successful", booking_status="confirmed")
    with patch(
        "services.payment_recovery.fetch_order_payments",
        AsyncMock(
            return_value=[{"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "failed"}]
        ),
    ):
        assert await payment_recovery.check_order(conn, ORDER) is None
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("expire,due,show_open", [(False, False, True), (True, True, True), (True, False, False)])
async def test_check_order_failed_payment_updates_or_releases(expire, due, show_open):
    conn = tx_conn()
    conn.fetchrow.return_value = order_row(due=due, show_open=show_open)
    with (
        patch(
            "services.payment_recovery.fetch_order_payments",
            AsyncMock(
                return_value=[{"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "failed"}]
            ),
        ),
        patch("services.payment_recovery.release_booking", AsyncMock()) as release,
    ):
        await payment_recovery.check_order(conn, ORDER, expire=expire)
    if expire and (due or not show_open):
        release.assert_awaited_once()
    else:
        assert conn.execute.await_count == 1


@pytest.mark.asyncio
async def test_expire_no_order_paths():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    assert await payment_recovery.expire_no_order(conn) is False

    conn.fetchrow.return_value = {"id": BOOKING, "show_id": SHOW}
    conn.fetchval.return_value = False
    with patch("services.payment_recovery.release_booking", AsyncMock()) as release:
        assert await payment_recovery.expire_no_order(conn) is True
        release.assert_awaited_once()

    conn.fetchval.return_value = True
    with patch("services.payment_recovery.release_booking", AsyncMock()) as release:
        assert await payment_recovery.expire_no_order(conn) is True
        release.assert_not_awaited()


@pytest.mark.asyncio
async def test_recover_one_order_success_and_empty():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    assert await payment_recovery.recover_one_order(conn) is None
    conn.fetchrow.return_value = {"id": "po", "razorpay_order_id": ORDER, "recovery_attempts": 1}
    with patch("services.payment_recovery.check_order", AsyncMock()) as check:
        await payment_recovery.recover_one_order(conn)
        check.assert_awaited_once_with(conn, ORDER, expire=True)


@pytest.mark.asyncio
async def test_recover_one_order_retries_on_failure():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": "po", "razorpay_order_id": ORDER, "recovery_attempts": 2}
    with patch("services.payment_recovery.check_order", AsyncMock(side_effect=RuntimeError("boom"))):
        await payment_recovery.recover_one_order(conn)
    assert any("recovery_attempts = recovery_attempts + 1" in str(c.args[0]) for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_deliver_ticket_email_paths():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    await payment_recovery.deliver_one_ticket_email(conn, AsyncMock())

    conn.fetchrow.return_value = {"id": "po", "booking_id": BOOKING, "created_by": USER, "ticket_email_attempts": 2}
    sender = AsyncMock()
    await payment_recovery.deliver_one_ticket_email(conn, sender)
    sender.assert_awaited_once_with(conn, BOOKING, USER)
    assert any("next_ticket_email_at = NULL" in str(c.args[0]) for c in conn.execute.await_args_list)

    conn.fetchrow.return_value = {"id": "po", "booking_id": BOOKING, "created_by": USER, "ticket_email_attempts": 2}
    sender = AsyncMock(side_effect=RuntimeError("mail"))
    await payment_recovery.deliver_one_ticket_email(conn, sender)
    assert any("ticket_email_attempts = $2" in str(c.args[0]) for c in conn.execute.await_args_list)


# ---------------------------------------------------------------------------
# payment_availability.py
# ---------------------------------------------------------------------------


def test_payment_availability_all_outcomes_and_per_groups():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [
        {
            "n": 2,
            "outcome": "success",
            "operation": "payment.order.create",
            "day": start.date(),
            "first_at": start,
            "last_at": start + timedelta(days=31),
        },
        {
            "n": 1,
            "outcome": "pending",
            "operation": "payment.verify",
            "day": start.date(),
            "first_at": start,
            "last_at": start + timedelta(days=31),
        },
        {
            "n": 1,
            "outcome": "rejected",
            "operation": "payment.verify",
            "day": start.date(),
            "first_at": None,
            "last_at": None,
        },
        {
            "n": 1,
            "outcome": "gateway_error",
            "operation": "refund.create",
            "day": start.date(),
            "first_at": start,
            "last_at": start + timedelta(days=31),
        },
        {
            "n": 1,
            "outcome": "weird",
            "operation": "webhook.payment",
            "day": start.date(),
            "first_at": start,
            "last_at": start + timedelta(days=31),
        },
    ]
    rep = payment_availability.summarize(rows, start, start + timedelta(days=31))
    assert rep["totals"]["app_error"] == 1
    assert rep["totals"]["rejected"] == 1
    assert "payment.order.create" in rep["by_operation"]


@pytest.mark.asyncio
async def test_payment_availability_report_queries_and_summarizes():
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    rep = await payment_availability.availability_report(conn, 45, now=now)
    assert rep["window"]["from"].startswith("2026-10")
    conn.fetch.assert_awaited_once()


# ---------------------------------------------------------------------------
# payment_audit.py
# ---------------------------------------------------------------------------


def test_audit_sensitive_allowlist_and_uuid_row():
    assert payment_audit.sanitize({"card_number": "4111", "order_id": "order_1"}) == {
        "card_number": "[redacted]",
        "order_id": "order_1",
    }
    event = payment_audit.AuditEvent("op", booking_id=BOOKING, actor_user_id=USER, request={"x": "y"})
    row = payment_audit._row(event)
    assert row[3] == BOOKING and row[4] == USER
    assert json.loads(row[14]) == {"x": "y"}


@pytest.mark.asyncio
async def test_audit_queue_worker_and_close(monkeypatch):
    conn = AsyncMock()
    pool = MagicMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool.acquire.return_value = acquire
    monkeypatch.setattr(payment_audit, "_writer_pool", pool)
    await payment_audit._insert(conn, [payment_audit.AuditEvent("x")])
    conn.executemany.assert_awaited_once()

    q = asyncio.Queue()
    q.put_nowait(payment_audit.AuditEvent("x"))
    monkeypatch.setattr(payment_audit, "_queue", q)
    monkeypatch.setattr(payment_audit, "_get_writer_pool", AsyncMock(return_value=pool))
    worker = asyncio.create_task(payment_audit._drain())
    await asyncio.sleep(0)
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker


@pytest.mark.asyncio
async def test_audit_write_queue_full_and_record_normalizes(monkeypatch):
    class FullQueue:
        def put_nowait(self, value):
            raise asyncio.QueueFull

    monkeypatch.setattr(payment_audit, "_queue", FullQueue())
    monkeypatch.setattr(
        payment_audit, "_worker", SimpleNamespace(done=lambda: False, get_loop=lambda: asyncio.get_running_loop())
    )
    await payment_audit._write(payment_audit.AuditEvent("x"))

    monkeypatch.setattr(payment_audit, "_write", AsyncMock(side_effect=RuntimeError("no")))
    event = payment_audit.AuditEvent("x", outcome="bad", source="bad")
    await payment_audit.record(event)
    assert event.outcome == "app_error" and event.source == "api"


@pytest.mark.asyncio
async def test_audit_close_resets_state(monkeypatch):
    monkeypatch.setattr(payment_audit, "_queue", asyncio.Queue())
    worker = MagicMock()
    worker.cancel = MagicMock()
    monkeypatch.setattr(payment_audit, "_worker", worker)
    pool = MagicMock()
    pool.close = AsyncMock()
    monkeypatch.setattr(payment_audit, "_writer_pool", pool)
    await payment_audit.close()
    assert payment_audit._queue is None and payment_audit._worker is None and payment_audit._writer_pool is None


@pytest.mark.asyncio
async def test_audit_classify_and_audited_more_statuses(monkeypatch):
    assert payment_audit.classify_exception(TimeoutError()) == "gateway_error"
    assert payment_audit.classify_exception(ValueError()) == "app_error"

    record = AsyncMock()
    monkeypatch.setattr(payment_audit, "record", record)
    with pytest.raises(HTTPException):
        async with payment_audit.audited(payment_audit.AuditEvent("x")):
            raise HTTPException(404, "bad")
    assert record.await_args.args[0].outcome == "rejected"

    with pytest.raises(HTTPException):
        async with payment_audit.audited(payment_audit.AuditEvent("x")):
            raise HTTPException(503, "gateway")
    assert record.await_args.args[0].outcome == "gateway_error"


# ---------------------------------------------------------------------------
# transfer reimbursement
# ---------------------------------------------------------------------------


def test_transfer_reimbursement_validation(monkeypatch):
    ref = "d8a19e80-1ba8-4d1c-b10d-67432efe34e2"
    monkeypatch.delenv("RAZORPAYX_TEST_KEY_ID", raising=False)
    with pytest.raises(transfer_reimbursement.PayoutTestError, match="credentials"):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(ref), 100)

    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "abc")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "bad")
    with pytest.raises(transfer_reimbursement.PayoutTestError, match="account number"):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(ref), 100)

    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "123456")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_test")
    with pytest.raises(transfer_reimbursement.PayoutTestError, match="100 paise"):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(ref), 99)

    with pytest.raises(transfer_reimbursement.PayoutTestError, match="valid payout ID"):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(ref), 100, "bad")


def test_transfer_reimbursement_http_and_response_validation(monkeypatch):
    import httpx
    from uuid import UUID

    ref = UUID("d8a19e80-1ba8-4d1c-b10d-67432efe34e2")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "123456")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_test")

    response = MagicMock(status_code=400)
    response.raise_for_status.side_effect = httpx.HTTPStatusError("bad", request=MagicMock(), response=response)
    client = MagicMock()
    client.post.return_value = response
    cm = MagicMock()
    cm.__enter__.return_value = client
    cm.__exit__.return_value = False
    with patch("services.transfer_reimbursement.httpx.Client", return_value=cm):
        with pytest.raises(transfer_reimbursement.PayoutTestError, match="HTTP 400"):
            transfer_reimbursement.run_test_payout(ref, 100)

    response2 = MagicMock(status_code=200)
    response2.raise_for_status.return_value = None
    response2.json.side_effect = ValueError("bad json")
    client2 = MagicMock()
    client2.post.return_value = response2
    cm2 = MagicMock()
    cm2.__enter__.return_value = client2
    cm2.__exit__.return_value = False
    with patch("services.transfer_reimbursement.httpx.Client", return_value=cm2):
        with pytest.raises(transfer_reimbursement.PayoutTestError, match="Could not confirm"):
            transfer_reimbursement.run_test_payout(ref, 100)

    response3 = MagicMock(status_code=200)
    response3.raise_for_status.return_value = None
    response3.json.return_value = {
        "fund_account_id": "fa_test",
        "amount": 100,
        "currency": "INR",
        "reference_id": str(ref),
        "id": "pout_1",
        "status": "processed",
    }
    client3 = MagicMock()
    client3.post.return_value = response3
    cm3 = MagicMock()
    cm3.__enter__.return_value = client3
    cm3.__exit__.return_value = False
    with patch("services.transfer_reimbursement.httpx.Client", return_value=cm3):
        result = transfer_reimbursement.run_test_payout(ref, 100)
    assert result["payout_id"] == "pout_1"

    response4 = MagicMock(status_code=200)
    response4.raise_for_status.return_value = None
    response4.json.return_value = {
        "fund_account_id": "wrong",
        "amount": 100,
        "currency": "INR",
        "reference_id": str(ref),
        "id": "pout_1",
        "status": "processed",
    }
    client4 = MagicMock()
    client4.post.return_value = response4
    cm4 = MagicMock()
    cm4.__enter__.return_value = client4
    cm4.__exit__.return_value = False
    with patch("services.transfer_reimbursement.httpx.Client", return_value=cm4):
        with pytest.raises(transfer_reimbursement.PayoutTestError, match="does not match"):
            transfer_reimbursement.run_test_payout(ref, 100)


# ---------------------------------------------------------------------------
# transfer notifier
# ---------------------------------------------------------------------------


def test_transfer_notifier_remaining_helpers():
    assert transfer_notifier._rupees("100") == "₹1.00"
    assert transfer_notifier._rupees("bad") == "the amount"
    assert transfer_notifier.whatsapp_number("+91 98765 43210") == "+919876543210"
    assert transfer_notifier.whatsapp_number("123") is None
    assert transfer_notifier.whatsapp_configured() is False


@pytest.mark.asyncio
async def test_transfer_notifier_delivery_failure_is_recorded(monkeypatch):
    conn = MagicMock()
    conn.execute = AsyncMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": "d1",
                "notification_id": "n1",
                "user_id": "u1",
                "event_name": "transfer.accepted",
                "channel": "email",
                "attempts": 1,
            }
        ]
    )
    conn.fetchrow = AsyncMock(
        return_value={"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {"event_title": "Show"}}
    )
    monkeypatch.setattr(transfer_notifier, "GMAIL_USER", "g")
    monkeypatch.setattr(transfer_notifier, "GMAIL_APP_PASSWORD", "p")
    monkeypatch.setattr(transfer_notifier, "_send_email", AsyncMock(side_effect=RuntimeError("smtp")))
    await transfer_notifier.deliver_pending(conn)
    assert any("status = $2" in str(c.args[0]) for c in conn.execute.await_args_list)


# ---------------------------------------------------------------------------
# transfer_demo_payments remaining branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_open_checkout_rejects_missing_and_expired(monkeypatch):
    monkeypatch.setattr(transfer_demo_payments, "enabled", lambda: True)
    conn = tx_conn()
    tr = {
        "to_user_id": USER,
        "requested_share_paise": 100,
        "status": "pending",
        "ticket_used": False,
        "ticket_status": "valid",
        "booking_status": "confirmed",
    }
    monkeypatch.setattr(
        transfer_demo_payments.transfers,
        "_load_for_update",
        AsyncMock(side_effect=[None, tr]),
    )
    with pytest.raises(TransferError, match="Transfer not found"):
        await transfer_demo_payments.open_checkout(conn, BOOKING, USER)

    conn.fetchval.return_value = False
    with pytest.raises(TransferError, match="expired"):
        await transfer_demo_payments.open_checkout(conn, BOOKING, USER)


@pytest.mark.asyncio
async def test_demo_open_checkout_rejects_bad_original_and_order(monkeypatch):
    monkeypatch.setattr(transfer_demo_payments, "enabled", lambda: True)
    conn = tx_conn()
    conn.fetchrow.return_value = None
    conn.fetchval.return_value = True
    monkeypatch.setattr(
        transfer_demo_payments.transfers,
        "_load_for_update",
        AsyncMock(
            return_value={
                "to_user_id": USER,
                "requested_share_paise": 100,
                "status": "pending",
                "ticket_used": False,
                "ticket_status": "valid",
                "booking_status": "confirmed",
            }
        ),
    )
    monkeypatch.setattr(
        transfer_demo_payments.transfers,
        "quote_demo_share",
        AsyncMock(return_value={"transaction_id": "pay_orig", "amount": 100, "captured_paise": 100}),
    )
    monkeypatch.setattr(
        transfer_demo_payments,
        "gateway",
        AsyncMock(
            return_value={"id": "pay_orig", "status": "failed", "currency": "INR", "amount": 100, "amount_refunded": 0}
        ),
    )
    with pytest.raises(TransferError, match="cannot cover"):
        await transfer_demo_payments.open_checkout(conn, BOOKING, USER)

    transfer_demo_payments.gateway = AsyncMock(
        side_effect=[
            {"id": "pay_orig", "status": "captured", "currency": "INR", "amount": 100, "amount_refunded": 0},
            {"id": "bad", "amount": 100, "currency": "INR"},
        ]
    )
    with pytest.raises(TransferError, match="invalid test order"):
        await transfer_demo_payments.open_checkout(conn, BOOKING, USER)


@pytest.mark.asyncio
async def test_demo_reconcile_unverified_refund_and_existing_refund(monkeypatch):
    monkeypatch.setattr(transfer_demo_payments, "enabled", lambda: True)
    bad = {
        **{
            "transfer_id": BOOKING,
            "razorpay_order_id": ORDER,
            "amount_paise": 100,
            "original_payment_id": "pay_original",
            "recipient_payment_id": "pay_friend",
            "refund_target": "recipient",
            "refund_id": None,
            "refund_status": "pending",
        }
    }
    monkeypatch.setattr(
        transfer_demo_payments,
        "gateway",
        AsyncMock(
            return_value={"id": "bad", "payment_id": "wrong", "amount": 100, "currency": "INR", "status": "processed"}
        ),
    )
    with pytest.raises(TransferError, match="unverified refund"):
        await transfer_demo_payments.reconcile(tx_conn(), bad)

    row = {**bad, "refund_id": "rfnd_old"}
    monkeypatch.setattr(
        transfer_demo_payments,
        "gateway",
        AsyncMock(
            return_value={
                "id": "rfnd_old",
                "payment_id": "pay_friend",
                "amount": 100,
                "currency": "INR",
                "status": "processed",
            }
        ),
    )
    assert await transfer_demo_payments.reconcile(tx_conn(), row) == "recipient_refund_processed"


# ---------------------------------------------------------------------------
# payment_admin.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_admin_reconciliation_and_settlement_errors():
    conn = tx_conn()
    req = payment_admin.SettlementImportRequest(from_date=date(2026, 12, 1), to_date=date(2026, 12, 2))
    with patch.object(payment_admin.reconciliation, "build_report", AsyncMock(side_effect=ValueError("bad"))) as build:
        with pytest.raises(HTTPException) as exc:
            await payment_admin.get_reconciliation(date(2026, 12, 1), date(2026, 12, 2), {"id": USER}, conn)
        assert exc.value.status_code == 400
        build.assert_awaited_once()

    with patch.object(payment_admin.reconciliation, "build_report", AsyncMock(side_effect=RuntimeError("down"))):
        with pytest.raises(HTTPException) as exc:
            await payment_admin.get_reconciliation(date(2026, 12, 1), date(2026, 12, 2), {"id": USER}, conn)
        assert exc.value.status_code == 503

    with patch.object(payment_admin.settlements, "import_settlements", AsyncMock(side_effect=ValueError("bad"))):
        with pytest.raises(HTTPException) as exc:
            await payment_admin.import_settlements(req, {"id": USER}, conn)
        assert exc.value.status_code == 400

    with patch.object(payment_admin.settlements, "import_settlements", AsyncMock(side_effect=RuntimeError("down"))):
        with pytest.raises(HTTPException) as exc:
            await payment_admin.import_settlements(req, {"id": USER}, conn)
        assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_payment_admin_list_settlements_availability_and_audit():
    conn = tx_conn()
    conn.fetch.return_value = [
        {"gateway_settlement_id": "s1", "status": "processed", "request": '{"x":1}', "response": {"y": 2}}
    ]
    rows = await payment_admin.list_settlements(50, {"id": USER}, conn)
    assert rows[0]["gateway_settlement_id"] == "s1"

    with patch.object(payment_admin.payment_availability, "availability_report", AsyncMock(return_value={"ok": True})):
        assert await payment_admin.get_availability(30, {"id": USER}, conn) == {"ok": True}

    conn.fetch.return_value = [
        {"id": "a1", "request": '{"x":1}', "response": '{"y":2}'},
    ]
    result = await payment_admin.list_audit(None, None, 100, {"id": USER}, conn)
    assert result[0]["request"] == {"x": 1}

    conn.fetch.return_value = [{"id": "a2", "request": '{"x":1}', "response": '{"y":2}'}]
    await payment_admin.list_audit(BOOKING, PAYMENT, 10, {"id": USER}, conn)
    args = conn.fetch.await_args.args
    assert args[-3:] == (BOOKING, PAYMENT, 10)


# ---------------------------------------------------------------------------
# routers/payments.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payments_getters_and_statuses():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": "p1"}
    assert await payments.get_payment_for_booking(BOOKING, {"id": USER}, conn) == {"id": "p1"}
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException):
        await payments.get_payment_for_booking(BOOKING, {"id": USER}, conn)

    conn.fetchrow.return_value = {"status": "confirmed", "order_status": "successful"}
    with patch.object(payments, "existing_receipt", AsyncMock(return_value="TF-1")):
        assert (await payments.payment_status(BOOKING, {"id": USER}, conn))["status"] == "success"

    for booking_status, order_status, expected in [
        ("confirmed", "successful_needs_review", "success"),
        ("pending", "verification_pending", "pending"),
        ("pending", "authorized", "pending"),
        ("pending", "created", "open"),
    ]:
        conn.fetchrow.return_value = {"status": booking_status, "order_status": order_status}
        if booking_status == "confirmed" and order_status == "successful_needs_review":
            with patch.object(payments, "existing_receipt", AsyncMock(return_value=None)):
                result = await payments.payment_status(BOOKING, {"id": USER}, conn)
        else:
            result = await payments.payment_status(BOOKING, {"id": USER}, conn)
        assert result["status"] == expected

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException):
        await payments.payment_status(BOOKING, {"id": USER}, conn)


@pytest.mark.asyncio
async def test_payments_attempts_endpoint():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException):
        await payments.get_payment_attempts(BOOKING, {"id": USER}, conn)

    conn.fetchrow.return_value = {"status": "confirmed"}
    result = await payments.get_payment_attempts(BOOKING, {"id": USER}, conn)
    assert result["retry_allowed"] is False

    conn.fetchrow.return_value = {"status": "pending"}
    with patch.object(
        payments.payment_retry,
        "check_attempts",
        AsyncMock(
            return_value={"state": "failed", "retry_allowed": True, "verify_available": False, "message": "retry"}
        ),
    ):
        result = await payments.get_payment_attempts(BOOKING, {"id": USER}, conn)
    assert result["retry_allowed"] is True


@pytest.mark.asyncio
async def test_payments_create_order_validation_and_gateway_errors(monkeypatch):
    req = payments.CreateOrderRequest(booking_id="bad")
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(req, {"id": USER}, tx_conn())
    assert exc.value.status_code == 404

    conn = tx_conn()
    conn.fetchrow.return_value = {"status": "confirmed", "total_amount": 49, "checkout_open": True}
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payments.CreateOrderRequest(booking_id=BOOKING), {"id": USER}, conn)
    assert exc.value.status_code == 400

    conn.fetchrow.return_value = {"status": "pending", "total_amount": 0, "checkout_open": True}
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payments.CreateOrderRequest(booking_id=BOOKING), {"id": USER}, conn)
    assert exc.value.status_code == 400

    conn.fetchrow.return_value = {"status": "pending", "total_amount": 49, "checkout_open": False}
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payments.CreateOrderRequest(booking_id=BOOKING), {"id": USER}, conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_payments_verify_invalid_inputs_and_order_mismatch(monkeypatch):
    audit = payment_audit.AuditEvent("payment.verify")
    conn = tx_conn()
    with patch.object(payments, "RAZORPAY_KEY_SECRET", ""):
        with pytest.raises(HTTPException) as exc:
            await payments._verify_payment(
                BOOKING,
                payments.VerifyRequest(razorpay_order_id="bad", razorpay_payment_id="bad", razorpay_signature="x"),
                {"id": USER},
                conn,
                audit=audit,
            )
        assert exc.value.status_code == 400

    with patch.object(payments, "RAZORPAY_KEY_SECRET", "secret"):
        req = payments.VerifyRequest(razorpay_order_id=ORDER, razorpay_payment_id=PAYMENT, razorpay_signature="wrong")
        with pytest.raises(HTTPException) as exc:
            await payments._verify_payment(BOOKING, req, {"id": USER}, conn, audit=audit)
        assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_payments_webhook_size_and_missing_secret():
    request = MagicMock()

    async def chunks():
        yield b"x" * 65537

    request.stream = chunks
    with patch.object(payments, "RAZORPAY_WEBHOOK_SECRET", ""):
        with pytest.raises(HTTPException) as exc:
            await payments.payment_webhook(request, None, None, tx_conn())
        assert exc.value.status_code == 503

    with patch.object(payments, "RAZORPAY_WEBHOOK_SECRET", "secret"):
        with pytest.raises(HTTPException) as exc:
            await payments.payment_webhook(request, "sig", "eid", tx_conn())
        assert exc.value.status_code == 413


# ---------------------------------------------------------------------------
# routers/ticket_transfers.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ticket_transfer_admin_and_booking_routes():
    conn = tx_conn()
    with patch.object(ticket_transfers.svc, "list_admin_transfers", AsyncMock(return_value=[{"id": 1}])):
        assert await ticket_transfers.admin_transfers(2, 10, {"id": USER}, conn) == [{"id": 1}]

    with patch.object(ticket_transfers.svc, "booking_transfer_view", AsyncMock(return_value={"sent": []})):
        with patch.object(ticket_transfers.demo, "enabled", return_value=True):
            result = await ticket_transfers.booking_transfers(BOOKING, {"id": USER}, conn)
    assert result["demo_payment_available"] is True

    with patch.object(ticket_transfers.svc, "booking_transfer_view", AsyncMock(side_effect=TransferError(404, "no"))):
        with pytest.raises(HTTPException) as exc:
            await ticket_transfers.booking_transfers(BOOKING, {"id": USER}, conn)
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_ticket_transfer_create_and_forward_routes():
    body = ticket_transfers.TransferCreate(booking_id=BOOKING, seat_ids=["s1"], recipient="r@example.com")
    bg = MagicMock()
    transfer = {"id": "t1", "status": "pending", "recipient_name": "R", "seats": ["s1"], "invited": True}
    with patch.object(ticket_transfers.demo, "enabled", return_value=False):
        body.request_demo_payment = True
        with pytest.raises(HTTPException):
            await ticket_transfers.create_transfer(body, bg, {"id": USER}, tx_conn())

    body.request_demo_payment = False
    with patch.object(ticket_transfers.svc, "create_transfer", AsyncMock(return_value=transfer)):
        result = await ticket_transfers.create_transfer(body, bg, {"id": USER}, tx_conn())
    assert "must sign up" in result["message"]

    body2 = ticket_transfers.ForwardCreate(seat_ids=["s1"], recipient="r@example.com")
    transfer2 = {**transfer, "invited": False}
    with patch.object(ticket_transfers.svc, "forward_transfer", AsyncMock(return_value=transfer2)):
        result = await ticket_transfers.forward_transfer("t1", body2, bg, {"id": USER}, tx_conn())
    assert "Forwarded to R" in result["message"]

    with patch.object(ticket_transfers.svc, "forward_transfer", AsyncMock(side_effect=TransferError(409, "bad"))):
        with pytest.raises(HTTPException) as exc:
            await ticket_transfers.forward_transfer("t1", body2, bg, {"id": USER}, tx_conn())
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_ticket_transfer_overview_received_and_demo_routes():
    conn = tx_conn()
    result = {"received": [{"qr_data": "x"}, {"qr_data": None}]}
    with (
        patch.object(ticket_transfers.svc, "tickets_overview", AsyncMock(return_value=result)),
        patch.object(ticket_transfers.demo, "enabled", return_value=False),
        patch.object(ticket_transfers, "generate_qr_bytes", return_value=b"qr"),
    ):
        out = await ticket_transfers.tickets_overview({"id": USER}, conn)
    assert out["received"][0]["qr_image"] == b"qr"

    credentials = SimpleNamespace(credentials="token")
    with (
        patch.object(
            ticket_transfers, "verify_firebase_token", return_value={"email_verified": True, "email": "U@e.com"}
        ),
        patch.object(ticket_transfers.svc, "claim_verified_invitations", AsyncMock()) as claim,
        patch.object(ticket_transfers.svc, "list_received", AsyncMock(return_value=[{"qr_data": None}])),
        patch.object(ticket_transfers.demo, "enabled", return_value=True),
    ):
        out = await ticket_transfers.received_transfers({"id": USER, "email": "u@e.com"}, conn, credentials)
    claim.assert_awaited_once()


@pytest.mark.asyncio
async def test_ticket_transfer_demo_checkout_routes():
    bg = MagicMock()
    with patch.object(ticket_transfers.demo, "open_checkout", AsyncMock(return_value={"order_id": "o1"})):
        assert await ticket_transfers.demo_checkout("t1", bg, {"id": USER}, tx_conn()) == {"order_id": "o1"}

    with patch.object(ticket_transfers.demo, "open_checkout", AsyncMock(side_effect=TransferError(404, "no"))):
        with pytest.raises(HTTPException):
            await ticket_transfers.demo_checkout("t1", bg, {"id": USER}, tx_conn())

    with patch.object(ticket_transfers.demo, "enabled", return_value=False):
        with pytest.raises(HTTPException):
            await ticket_transfers.check_demo_checkout(BOOKING, bg, {"id": USER}, tx_conn())

    with (
        patch.object(ticket_transfers.demo, "enabled", return_value=True),
        patch.object(ticket_transfers.svc, "is_uuid", return_value=False),
    ):
        with pytest.raises(HTTPException):
            await ticket_transfers.check_demo_checkout(BOOKING, bg, {"id": USER}, tx_conn())

    conn = tx_conn()
    conn.fetchrow.return_value = {"transfer_id": BOOKING}
    with (
        patch.object(ticket_transfers.demo, "enabled", return_value=True),
        patch.object(ticket_transfers.svc, "is_uuid", return_value=True),
        patch.object(ticket_transfers.demo, "reconcile", AsyncMock(return_value="buyer_refund_processed")),
    ):
        assert await ticket_transfers.check_demo_checkout(BOOKING, bg, {"id": USER}, conn) == {
            "status": "buyer_refund_processed"
        }


@pytest.mark.asyncio
async def test_ticket_transfer_respond_cancel_pdf_routes():
    bg = MagicMock()
    transfer = {"id": "t1", "status": "accepted"}
    with (
        patch.object(ticket_transfers.svc, "respond_to_transfer", AsyncMock(return_value=transfer)),
        patch.object(ticket_transfers.svc, "received_ticket_data", AsyncMock(return_value={"id": "ticket"})),
        patch.object(ticket_transfers.send_transfer_response_email, "__call__", create=True),
    ):
        # BackgroundTasks is only inspected through add_task calls.
        result = await ticket_transfers._respond("t1", True, {"id": USER}, tx_conn(), bg)
        assert result == {"id": "t1", "status": "accepted"}

    with patch.object(ticket_transfers.svc, "respond_to_transfer", AsyncMock(side_effect=TransferError(404, "no"))):
        with pytest.raises(HTTPException):
            await ticket_transfers._respond("t1", False, {"id": USER}, tx_conn(), bg)

    with patch.object(ticket_transfers.svc, "cancel_transfer", AsyncMock(return_value={"status": "cancelled"})):
        result = await ticket_transfers.cancel_transfer("t1", bg, {"id": USER}, tx_conn())
    assert result["status"] == "cancelled"

    with patch.object(ticket_transfers.svc, "cancel_transfer", AsyncMock(side_effect=TransferError(409, "bad"))):
        with pytest.raises(HTTPException):
            await ticket_transfers.cancel_transfer("t1", bg, {"id": USER}, tx_conn())

    ticket = {"pdf": True}
    with (
        patch.object(ticket_transfers.svc, "received_ticket_data", AsyncMock(return_value=ticket)),
        patch.object(ticket_transfers, "ticket_pdf", return_value=b"%PDF"),
    ):
        response = await ticket_transfers.received_ticket_pdf("t1", {"id": USER}, tx_conn())
    assert isinstance(response, StreamingResponse)
    assert response.media_type == "application/pdf"
    assert response.headers["content-disposition"].startswith("attachment")

    with patch.object(ticket_transfers.svc, "received_ticket_data", AsyncMock(side_effect=TransferError(404, "no"))):
        with pytest.raises(HTTPException):
            await ticket_transfers.received_ticket_pdf("t1", {"id": USER}, tx_conn())
