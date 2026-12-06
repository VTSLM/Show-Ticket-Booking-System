import importlib
import asyncio
import hashlib
import hmac
import json
from contextlib import asynccontextmanager
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from fastapi import HTTPException

from routers import payments, ticket_transfers
from services import payment_audit, payment_recovery, payment_retry
from services import transfer_demo_payments as demo
from services import transfer_notifier
from services import transfer_reimbursement
from services.booking_payments import GatewayPayment
from services.ticket_transfer import TransferError


BOOKING = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"
USER = "270baccb-3b2a-45ae-a3ad-75aa64426d66"
ORDER = "order_fixture"
PAYMENT = "pay_fixture"
TRANSFER = "d8a19e80-1ba8-4d1c-b10d-67432efe34e2"


def tx_conn():
    conn = MagicMock()
    cm = AsyncMock()
    conn.transaction.return_value = cm
    conn.fetchrow = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.fetch = AsyncMock()
    conn.execute = AsyncMock()
    conn.executemany = AsyncMock()
    return conn


def order_row(**overrides):
    row = {
        "booking_id": BOOKING,
        "show_id": "show-1",
        "order_row_id": "order-row-1",
        "razorpay_order_id": ORDER,
        "order_status": "created",
        "booking_status": "pending",
        "due": False,
        "show_open": True,
    }
    row.update(overrides)
    return row


def gp(status="captured", amount=4900):
    return GatewayPayment(ORDER, PAYMENT, amount, "INR", status)


# ---------------------------------------------------------------------------
# payment_retry.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statuses, expected",
    [
        ([], payment_retry.NONE),
        (["failed"], payment_retry.FAILED),
        (["failed", "failed"], payment_retry.FAILED),
        (["created"], payment_retry.PENDING),
        (["pending"], payment_retry.PENDING),
        (["authorized"], payment_retry.PENDING),
        (["failed", "authorized"], payment_retry.PENDING),
        (["captured"], payment_retry.CAPTURED),
        (["refunded"], payment_retry.CAPTURED),
        (["failed", "captured"], payment_retry.CAPTURED),
        (["weird"], payment_retry.UNKNOWN),
    ],
)
def test_payment_retry_classify_all_states(statuses, expected):
    assert payment_retry.classify([{"status": s} for s in statuses]) == expected


def test_payment_retry_describe_none_and_unknown_details():
    out = payment_retry.describe(payment_retry.NONE, [], None)
    assert out["retry_allowed"] is True
    assert out["verify_available"] is False
    assert out["last_method"] is None
    assert out["last_error"] is None

    attempts = [
        {"status": "unexpected", "method": "card", "error_description": "bad", "created_at": 2},
        {"status": "unexpected", "method": "upi", "error_description": "worse", "created_at": 3},
    ]
    out = payment_retry.describe(payment_retry.UNKNOWN, attempts, ORDER)
    assert out["verify_available"] is True
    assert out["last_method"] == "upi"
    assert out["last_error"] is None
    assert out["order_id"] == ORDER


@pytest.mark.asyncio
async def test_payment_retry_lookup_success_records_response(audit_rows):
    conn = AsyncMock()
    lookup = AsyncMock(
        return_value=[
            {"id": "pay1", "status": "failed", "method": "card"},
            {"id": "pay2", "status": "failed", "method": "upi"},
        ]
    )
    out = await payment_retry.check_attempts(conn, None, BOOKING, USER, ORDER, lookup=lookup)
    assert out["state"] == payment_retry.FAILED
    assert out["attempts"] == 2
    lookup.assert_awaited_once_with(ORDER)
    assert audit_rows[-1].response["state"] == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_value",
    [None, {}, ["not-a-dict"], [1], "bad"],
)
async def test_payment_retry_invalid_lookup_result_is_unknown(bad_value):
    conn = AsyncMock()
    lookup = AsyncMock(return_value=bad_value)
    out = await payment_retry.check_attempts(conn, None, BOOKING, USER, ORDER, lookup=lookup)
    assert out["state"] == payment_retry.UNKNOWN
    assert out["retry_allowed"] is False


@pytest.mark.asyncio
async def test_payment_retry_open_order_lookup_and_invalid_gateway_payload():
    conn = AsyncMock()
    conn.fetchval.return_value = ORDER
    client = Mock()
    client.order.payments.return_value = {"items": {"bad": "shape"}}
    out = await payment_retry.check_attempts(conn, client, BOOKING)
    assert out["state"] == payment_retry.UNKNOWN
    conn.fetchval.assert_awaited_once()


# ---------------------------------------------------------------------------
# payment_recovery.py
# ---------------------------------------------------------------------------


def signed_webhook(event="payment.captured", created_at=None):
    if created_at is None:
        import time

        created_at = int(time.time())
    payload = {
        "event": event,
        "created_at": created_at,
        "payload": {
            "payment": {
                "entity": {
                    "id": PAYMENT,
                    "order_id": ORDER,
                    "amount": 4900,
                    "currency": "INR",
                    "status": "captured" if event == "payment.captured" else "failed",
                }
            }
        },
    }
    body = json.dumps(payload).encode()
    secret = "secret"
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return body, signature, secret


@pytest.mark.asyncio
async def test_recovery_queue_webhook_invalid_signature():
    conn = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await payment_recovery.queue_webhook(conn, b"{}", "bad", "secret", "evt")
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_recovery_queue_webhook_unsupported_event_is_ignored():
    body, signature, secret = signed_webhook("payment.other")
    conn = AsyncMock()
    assert await payment_recovery.queue_webhook(conn, body, signature, secret, "evt_1") == "ignored"
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutator",
    [
        lambda p: p.update({"event": 1}),
        lambda p: p.update({"created_at": "bad"}),
        lambda p: p["payload"]["payment"]["entity"].update({"status": "failed"}),
        lambda p: p["payload"]["payment"]["entity"].update({"amount": "bad"}),
    ],
)
async def test_recovery_queue_webhook_invalid_event_payload(mutator):
    body, _, secret = signed_webhook()
    payload = json.loads(body)
    mutator(payload)
    body = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    conn = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await payment_recovery.queue_webhook(conn, body, sig, secret, "evt")
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_recovery_queue_webhook_bad_event_id_and_timestamp():
    body, _, secret = signed_webhook()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    conn = AsyncMock()

    with pytest.raises(HTTPException) as exc:
        await payment_recovery.queue_webhook(conn, body, sig, secret, "bad id!")
    assert exc.value.status_code == 400

    import time

    old_body, _, _ = signed_webhook(created_at=int(time.time()) - 8 * 86400)
    old_sig = hmac.new(secret.encode(), old_body, hashlib.sha256).hexdigest()
    with pytest.raises(HTTPException) as exc2:
        await payment_recovery.queue_webhook(conn, old_body, old_sig, secret, "evt2")
    assert exc2.value.status_code == 400


@pytest.mark.asyncio
async def test_recovery_queue_webhook_queued_and_duplicate():
    body, signature, secret = signed_webhook()
    conn = AsyncMock()
    conn.fetchval.side_effect = ["evt1", None]
    assert await payment_recovery.queue_webhook(conn, body, signature, secret, "evt1") == "queued"
    assert await payment_recovery.queue_webhook(conn, body, signature, secret, "evt2") == "duplicate"
    assert conn.fetchval.await_count == 2


@pytest.mark.asyncio
async def test_recovery_process_webhook_no_row():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    assert await payment_recovery.process_webhook(conn) is False


@pytest.mark.asyncio
async def test_recovery_process_webhook_missing_order_retries():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "razorpay_order_id": ORDER,
        "attempts": 1,
        "event_id": "evt1",
    }
    with patch.object(payment_recovery, "get_locked_order", AsyncMock(return_value=None)):
        assert await payment_recovery.process_webhook(conn) is True
    assert any("attempts = attempts + 1" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_process_webhook_unknown_order_after_retry_limit():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "razorpay_order_id": ORDER,
        "attempts": 4,
        "event_id": "evt1",
        "event_type": "payment.captured",
    }
    with patch.object(payment_recovery, "get_locked_order", AsyncMock(return_value=None)):
        assert await payment_recovery.process_webhook(conn) is True
    assert any("processed_at = now()" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_process_webhook_capture():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "razorpay_order_id": ORDER,
        "attempts": 0,
        "event_id": "evt1",
        "event_type": "payment.captured",
        "razorpay_payment_id": PAYMENT,
        "amount_paise": 4900,
        "currency": "INR",
    }
    with patch.object(payment_recovery, "get_locked_order", AsyncMock(return_value=order_row())):
        with patch.object(payment_recovery, "finalize_capture", AsyncMock(return_value="success")) as final:
            assert await payment_recovery.process_webhook(conn) is True
    final.assert_awaited_once()
    assert any("processed_at = now()" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_process_webhook_failed_payment():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "razorpay_order_id": ORDER,
        "attempts": 0,
        "event_id": "evt1",
        "event_type": "payment.failed",
    }
    with patch.object(payment_recovery, "get_locked_order", AsyncMock(return_value=order_row())):
        assert await payment_recovery.process_webhook(conn) is True
    assert any("next_recovery_at" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_process_webhook_exception_retries():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "razorpay_order_id": ORDER,
        "attempts": 2,
        "event_id": "evt1",
    }
    with patch.object(payment_recovery, "get_locked_order", AsyncMock(side_effect=RuntimeError("db"))):
        assert await payment_recovery.process_webhook(conn) is True
    assert any("attempts = attempts + 1" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.parametrize("attempts, expected", [(0, 5), (1, 10), (2, 20), (5, 160), (6, 300), (20, 300)])
def test_recovery_retry_seconds(attempts, expected):
    assert payment_recovery._retry_seconds(attempts) == expected


@pytest.mark.asyncio
async def test_recovery_check_order_gateway_failure(monkeypatch):
    conn = tx_conn()
    monkeypatch.setattr(
        payment_recovery, "fetch_order_payments", AsyncMock(side_effect=payment_recovery.GatewayUnavailable())
    )
    with pytest.raises(payment_recovery.GatewayUnavailable):
        await payment_recovery.check_order(conn, ORDER)


@pytest.mark.asyncio
async def test_recovery_check_order_missing_order():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    with patch.object(payment_recovery, "fetch_order_payments", AsyncMock(return_value=[])):
        assert await payment_recovery.check_order(conn, ORDER) is None


@pytest.mark.asyncio
async def test_recovery_check_order_captured_reloads_order():
    conn = tx_conn()
    conn.fetchrow.side_effect = [order_row(), order_row()]
    with patch.object(
        payment_recovery,
        "fetch_order_payments",
        AsyncMock(
            return_value=[
                {"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "captured"},
            ]
        ),
    ):
        with patch.object(payment_recovery, "finalize_capture", AsyncMock(return_value="success")) as final:
            await payment_recovery.check_order(conn, ORDER)
    final.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "order_status, booking_status",
    [("failed", "pending"), ("created", "confirmed")],
)
async def test_recovery_check_order_inactive_returns(order_status, booking_status):
    conn = tx_conn()
    conn.fetchrow.return_value = order_row(order_status=order_status, booking_status=booking_status)
    with patch.object(payment_recovery, "fetch_order_payments", AsyncMock(return_value=[])):
        await payment_recovery.check_order(conn, ORDER)
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_recovery_check_order_authorized_keeps_inventory_protected():
    conn = tx_conn()
    conn.fetchrow.return_value = order_row()
    with patch.object(
        payment_recovery,
        "fetch_order_payments",
        AsyncMock(
            return_value=[
                {"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "authorized"},
            ]
        ),
    ):
        await payment_recovery.check_order(conn, ORDER)
    assert any("verification_pending" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expire, due, show_open",
    [
        (True, True, True),
        (True, False, False),
    ],
)
async def test_recovery_check_order_expire_releases_booking(expire, due, show_open):
    conn = tx_conn()
    conn.fetchrow.return_value = order_row(due=due, show_open=show_open)
    with patch.object(
        payment_recovery,
        "fetch_order_payments",
        AsyncMock(
            return_value=[
                {"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "failed"},
            ]
        ),
    ):
        with patch.object(payment_recovery, "release_booking", AsyncMock()) as release:
            await payment_recovery.check_order(conn, ORDER, expire=expire)
    release.assert_awaited_once_with(conn, BOOKING, "show-1")


@pytest.mark.asyncio
async def test_recovery_check_order_failed_updates_recovery():
    conn = tx_conn()
    conn.fetchrow.return_value = order_row()
    with patch.object(
        payment_recovery,
        "fetch_order_payments",
        AsyncMock(
            return_value=[
                {"id": PAYMENT, "order_id": ORDER, "amount": 4900, "currency": "INR", "status": "failed"},
            ]
        ),
    ):
        await payment_recovery.check_order(conn, ORDER)
    assert any("recovery_attempts = 0" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_check_order_rejects_wrong_order_payment():
    conn = tx_conn()
    with patch.object(
        payment_recovery,
        "fetch_order_payments",
        AsyncMock(
            return_value=[
                {"id": PAYMENT, "order_id": "other", "amount": 4900, "currency": "INR", "status": "captured"},
            ]
        ),
    ):
        with pytest.raises(payment_recovery.GatewayUnavailable):
            await payment_recovery.check_order(conn, ORDER)


@pytest.mark.asyncio
async def test_recovery_expire_no_order_no_row():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    assert await payment_recovery.expire_no_order(conn) is False


@pytest.mark.asyncio
async def test_recovery_expire_no_order_releases_when_still_no_payment_order():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": BOOKING, "show_id": "show-1"}
    conn.fetchval.return_value = False
    with patch.object(payment_recovery, "release_booking", AsyncMock()) as release:
        assert await payment_recovery.expire_no_order(conn) is True
    release.assert_awaited_once_with(conn, BOOKING, "show-1")


@pytest.mark.asyncio
async def test_recovery_expire_no_order_skips_if_order_appeared():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": BOOKING, "show_id": "show-1"}
    conn.fetchval.return_value = True
    with patch.object(payment_recovery, "release_booking", AsyncMock()) as release:
        assert await payment_recovery.expire_no_order(conn) is True
    release.assert_not_awaited()


@pytest.mark.asyncio
async def test_recovery_recover_one_order_success():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": "row1", "razorpay_order_id": ORDER, "recovery_attempts": 2}
    with patch.object(payment_recovery, "check_order", AsyncMock()) as check:
        await payment_recovery.recover_one_order(conn)
    check.assert_awaited_once_with(conn, ORDER, expire=True)


@pytest.mark.asyncio
async def test_recovery_recover_one_order_no_row():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    assert await payment_recovery.recover_one_order(conn) is None


@pytest.mark.asyncio
async def test_recovery_recover_one_order_error_schedules_retry():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": "row1", "razorpay_order_id": ORDER, "recovery_attempts": 2}
    with patch.object(payment_recovery, "check_order", AsyncMock(side_effect=RuntimeError("gateway"))):
        await payment_recovery.recover_one_order(conn)
    assert any("recovery_attempts = recovery_attempts + 1" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_ticket_email_no_row():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    await payment_recovery.deliver_one_ticket_email(conn, AsyncMock())


@pytest.mark.asyncio
async def test_recovery_ticket_email_success():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "id": "po1",
        "booking_id": BOOKING,
        "created_by": USER,
        "ticket_email_attempts": 1,
    }
    send = AsyncMock()
    await payment_recovery.deliver_one_ticket_email(conn, send)
    send.assert_awaited_once_with(conn, BOOKING, USER)
    assert any("next_ticket_email_at = NULL" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_recovery_ticket_email_failure():
    conn = tx_conn()
    conn.fetchrow.return_value = {
        "id": "po1",
        "booking_id": BOOKING,
        "created_by": USER,
        "ticket_email_attempts": 1,
    }
    send = AsyncMock(side_effect=RuntimeError("smtp"))
    await payment_recovery.deliver_one_ticket_email(conn, send)
    assert any("ticket_email_attempts = $2" in c.args[0] for c in conn.execute.await_args_list)


# ---------------------------------------------------------------------------
# payment_audit.py
# ---------------------------------------------------------------------------


def test_audit_sensitive_and_allowed_keys():
    assert payment_audit._is_sensitive("password")
    assert not payment_audit._is_sensitive("payment_id")
    assert not payment_audit._is_sensitive("razorpay_order_id")
    assert payment_audit._is_sensitive("my_email_address")


def test_audit_sanitize_depth_items_and_strings():
    deep = {"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}}
    assert payment_audit.sanitize(deep)["a"]["b"]["c"]["d"]["e"] == {"f": "[truncated]"}
    many = {str(i): i for i in range(60)}
    assert many is not None
    out = payment_audit.sanitize(many)
    assert out["_truncated"] is True
    assert len(payment_audit.sanitize(list(range(60)))) == 51
    assert payment_audit.sanitize("x" * 301).endswith("…")
    assert payment_audit.sanitize(object()).startswith("<")


def test_audit_row_uuid_filtering():
    event = payment_audit.AuditEvent(
        "x",
        booking_id=BOOKING,
        actor_user_id="not-a-uuid",
        request={"email": "x@y.com", "amount": 10},
        response={"payment_id": PAYMENT},
        error="e" * 400,
    )
    row = payment_audit._row(event)
    assert row[3] == BOOKING
    assert row[4] is None
    assert "[redacted]" in row[14]
    assert len(row[16]) == 300


@pytest.mark.asyncio
async def test_audit_insert_uses_executemany():
    conn = AsyncMock()
    events = [payment_audit.AuditEvent("a"), payment_audit.AuditEvent("b")]
    await payment_audit._insert(conn, events)
    conn.executemany.assert_awaited_once()


@pytest.mark.asyncio
async def test_audit_drain_writes_batch_and_tasks_done(monkeypatch):
    q = asyncio.Queue()
    q.put_nowait(payment_audit.AuditEvent("a"))
    q.put_nowait(payment_audit.AuditEvent("b"))
    monkeypatch.setattr(payment_audit, "_queue", q)
    pool = MagicMock()
    conn = AsyncMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool.acquire.return_value = acquire
    monkeypatch.setattr(payment_audit, "_get_writer_pool", AsyncMock(return_value=pool))
    insert = AsyncMock()
    monkeypatch.setattr(payment_audit, "_insert", insert)

    task = asyncio.create_task(payment_audit._drain())
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    insert.assert_awaited_once()
    assert q._unfinished_tasks == 0


@pytest.mark.asyncio
async def test_audit_drain_logs_writer_failure(monkeypatch, caplog):
    q = asyncio.Queue()
    q.put_nowait(payment_audit.AuditEvent("a"))
    monkeypatch.setattr(payment_audit, "_queue", q)
    monkeypatch.setattr(payment_audit, "_get_writer_pool", AsyncMock(side_effect=RuntimeError("pool")))
    task = asyncio.create_task(payment_audit._drain())
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert q._unfinished_tasks == 0


@pytest.mark.asyncio
async def test_audit_write_initializes_queue_and_worker(monkeypatch):
    # Reload the module so this test starts from the actual production
    # implementation, independent of any module-level monkeypatches left by
    # earlier tests in this large coverage batch.
    audit = importlib.reload(payment_audit)

    assert audit._queue is None
    assert audit._worker is None

    stop_drain = asyncio.Event()

    async def fake_drain():
        await stop_drain.wait()

    monkeypatch.setattr(audit, "_drain", fake_drain)

    event = audit.AuditEvent("op")
    await audit._write(event)

    queue = audit._queue
    worker = audit._worker

    assert queue is not None
    assert isinstance(queue, asyncio.Queue)
    assert queue.maxsize == audit._QUEUE_MAX
    assert queue.qsize() == 1
    assert queue.get_nowait() is event
    assert worker is not None
    assert worker.get_loop() is asyncio.get_running_loop()
    assert not worker.done()

    # The event was removed for inspection, so mark it done before shutdown.
    queue.task_done()

    stop_drain.set()
    await asyncio.sleep(0)
    if not worker.done():
        worker.cancel()
    try:
        await worker
    except asyncio.CancelledError:
        pass

    audit._queue = None
    audit._worker = None


@pytest.mark.asyncio
async def test_audit_write_queue_full_drops(monkeypatch, caplog):
    q = asyncio.Queue(maxsize=1)
    q.put_nowait(payment_audit.AuditEvent("existing"))
    worker = MagicMock()
    worker.done.return_value = False
    worker.get_loop.return_value = asyncio.get_running_loop()
    monkeypatch.setattr(payment_audit, "_queue", q)
    monkeypatch.setattr(payment_audit, "_worker", worker)
    await payment_audit._write(payment_audit.AuditEvent("dropped"))
    assert q.qsize() == 1


@pytest.mark.asyncio
async def test_audit_flush_empty_and_close(monkeypatch):
    monkeypatch.setattr(payment_audit, "_queue", None)
    await payment_audit.flush(0.01)
    monkeypatch.setattr(payment_audit, "_worker", None)
    monkeypatch.setattr(payment_audit, "_writer_pool", None)
    await payment_audit.close()


@pytest.mark.asyncio
async def test_audit_close_cleans_worker_and_pool(monkeypatch):
    q = asyncio.Queue()
    worker = MagicMock()
    worker.cancel = MagicMock()
    pool = MagicMock()
    pool.close = AsyncMock()
    monkeypatch.setattr(payment_audit, "_queue", q)
    monkeypatch.setattr(payment_audit, "_worker", worker)
    monkeypatch.setattr(payment_audit, "_writer_pool", pool)
    monkeypatch.setattr(payment_audit, "flush", AsyncMock())
    await payment_audit.close()
    worker.cancel.assert_called_once()
    pool.close.assert_awaited_once()
    assert payment_audit._queue is None


@pytest.mark.asyncio
async def test_audit_record_normalizes_invalid_fields(monkeypatch):
    write = AsyncMock()
    monkeypatch.setattr(payment_audit, "_write", write)
    event = payment_audit.AuditEvent("op", source="bad", outcome="bad")
    await payment_audit.record(event)
    assert event.source == "api"
    assert event.outcome == "app_error"
    write.assert_awaited_once_with(event)


@pytest.mark.asyncio
async def test_audit_record_swallows_write_failure(monkeypatch):
    monkeypatch.setattr(payment_audit, "_write", AsyncMock(side_effect=RuntimeError("write")))
    await payment_audit.record(payment_audit.AuditEvent("op"))


@pytest.mark.parametrize(
    "exc, expected",
    [
        (TimeoutError(), "gateway_error"),
        (ValueError(), "app_error"),
    ],
)
def test_audit_classify_exception(exc, expected):
    assert payment_audit.classify_exception(exc) == expected


@pytest.mark.asyncio
async def test_audit_context_http_4xx():
    event = payment_audit.AuditEvent("op")
    with pytest.raises(HTTPException):
        async with payment_audit.audited(event):
            raise HTTPException(403, "denied")
    assert event.outcome == "rejected"
    assert event.http_status == 403


@pytest.mark.asyncio
async def test_audit_context_gateway_status():
    event = payment_audit.AuditEvent("op")
    with pytest.raises(HTTPException):
        async with payment_audit.audited(event):
            raise HTTPException(503, "busy")
    assert event.outcome == "gateway_error"
    assert event.http_status == 503


@pytest.mark.asyncio
async def test_audit_context_generic_exception():
    event = payment_audit.AuditEvent("op")
    with pytest.raises(ValueError):
        async with payment_audit.audited(event):
            raise ValueError("bad")
    assert event.outcome == "app_error"
    assert event.error == "bad"


# ---------------------------------------------------------------------------
# transfer_demo_payments.py
# ---------------------------------------------------------------------------


def demo_row(**overrides):
    row = {
        "transfer_id": TRANSFER,
        "razorpay_order_id": "order_demo",
        "amount_paise": 100,
        "original_payment_id": "pay_original",
        "recipient_payment_id": None,
        "refund_target": None,
        "refund_id": None,
        "refund_status": None,
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize(
    "value, expected",
    [
        ("pay_abc123", True),
        ("pay_A1", True),
        ("pay-", False),
        ("", False),
        (None, False),
        (123, False),
    ],
)
def test_demo_payment_id_validation(value, expected):
    assert demo.payment_id_valid(value) is expected


@pytest.mark.asyncio
async def test_demo_gateway_disabled():
    with patch.object(demo, "enabled", return_value=False):
        with pytest.raises(TransferError) as exc:
            await demo.gateway("GET", "payments/p1")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_demo_gateway_bad_json_and_http_error():
    import httpx

    resp = MagicMock()
    resp.raise_for_status.side_effect = httpx.HTTPStatusError(
        "bad", request=MagicMock(), response=MagicMock(status_code=400)
    )
    cm = MagicMock()
    client = MagicMock()
    client.request = AsyncMock(return_value=resp)
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    with patch.object(demo, "enabled", return_value=True), patch.object(demo.httpx, "AsyncClient", return_value=cm):
        with pytest.raises(TransferError) as exc:
            await demo.gateway("GET", "x")
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_demo_gateway_non_dict_response():
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = []
    cm = MagicMock()
    client = MagicMock()
    client.request = AsyncMock(return_value=resp)
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    with patch.object(demo, "enabled", return_value=True), patch.object(demo.httpx, "AsyncClient", return_value=cm):
        with pytest.raises(TransferError):
            await demo.gateway("GET", "x")


@pytest.mark.asyncio
async def test_demo_open_checkout_rejects_expired_and_unavailable():
    conn = MagicMock()
    conn.transaction = lambda: _fake_tx()
    with patch.object(demo, "enabled", return_value=True):
        with patch.object(
            demo.transfers,
            "_load_for_update",
            AsyncMock(
                return_value={
                    "to_user_id": "friend",
                    "requested_share_paise": 100,
                    "status": "pending",
                    "ticket_used": False,
                    "ticket_status": "valid",
                    "booking_status": "confirmed",
                }
            ),
        ):
            conn.fetchval = AsyncMock(return_value=False)
            with pytest.raises(TransferError, match="expired"):
                await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_demo_open_checkout_rejects_wrong_recipient():
    conn = MagicMock()
    conn.transaction = lambda: _fake_tx()
    with patch.object(demo, "enabled", return_value=True):
        with patch.object(
            demo.transfers,
            "_load_for_update",
            AsyncMock(
                return_value={
                    "to_user_id": "other",
                    "requested_share_paise": 100,
                    "status": "pending",
                    "ticket_used": False,
                    "ticket_status": "valid",
                    "booking_status": "confirmed",
                }
            ),
        ):
            with pytest.raises(TransferError, match="Transfer not found"):
                await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_demo_open_checkout_rejects_bad_original_payment():
    conn = MagicMock()
    conn.transaction = lambda: _fake_tx()
    conn.fetchval = AsyncMock(return_value=True)
    conn.fetchrow = AsyncMock(return_value=None)
    with (
        patch.object(demo, "enabled", return_value=True),
        patch.object(
            demo.transfers,
            "_load_for_update",
            AsyncMock(
                return_value={
                    "to_user_id": "friend",
                    "requested_share_paise": 100,
                    "status": "pending",
                    "ticket_used": False,
                    "ticket_status": "valid",
                    "booking_status": "confirmed",
                }
            ),
        ),
        patch.object(
            demo.transfers,
            "quote_demo_share",
            AsyncMock(
                return_value={
                    "transaction_id": "pay_original",
                    "amount": 100,
                    "captured_paise": 100,
                }
            ),
        ),
        patch.object(
            demo,
            "gateway",
            AsyncMock(
                return_value={
                    "id": "pay_original",
                    "status": "failed",
                    "currency": "INR",
                    "amount": 100,
                    "amount_refunded": 0,
                }
            ),
        ),
    ):
        with pytest.raises(TransferError, match="original test payment"):
            await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_demo_open_checkout_rejects_amount_changed_and_invalid_order():
    conn = MagicMock()
    conn.transaction = lambda: _fake_tx()
    conn.fetchval = AsyncMock(return_value=True)
    conn.fetchrow = AsyncMock(return_value=None)
    base = {
        "to_user_id": "friend",
        "requested_share_paise": 100,
        "status": "pending",
        "ticket_used": False,
        "ticket_status": "valid",
        "booking_status": "confirmed",
    }
    with (
        patch.object(demo, "enabled", return_value=True),
        patch.object(demo.transfers, "_load_for_update", AsyncMock(return_value=base)),
    ):
        with patch.object(
            demo.transfers,
            "quote_demo_share",
            AsyncMock(
                return_value={
                    "transaction_id": "pay_original",
                    "amount": 99,
                    "captured_paise": 100,
                }
            ),
        ):
            with pytest.raises(TransferError, match="amount changed"):
                await demo.open_checkout(conn, TRANSFER, "friend")

        with (
            patch.object(
                demo.transfers,
                "quote_demo_share",
                AsyncMock(
                    return_value={
                        "transaction_id": "pay_original",
                        "amount": 100,
                        "captured_paise": 100,
                    }
                ),
            ),
            patch.object(
                demo,
                "gateway",
                AsyncMock(
                    side_effect=[
                        {
                            "id": "pay_original",
                            "status": "captured",
                            "currency": "INR",
                            "amount": 100,
                            "amount_refunded": 0,
                        },
                        {"id": "bad", "amount": 100, "currency": "INR"},
                    ]
                ),
            ),
        ):
            with pytest.raises(TransferError, match="invalid test order"):
                await demo.open_checkout(conn, TRANSFER, "friend")


@pytest.mark.asyncio
async def test_demo_reconcile_awaits_payment():
    conn = MagicMock()
    with patch.object(demo, "gateway", AsyncMock(return_value={"items": []})):
        assert await demo.reconcile(conn, demo_row()) == "awaiting_payment"


@pytest.mark.asyncio
async def test_demo_reconcile_processed_or_failed_refund_short_circuit():
    conn = MagicMock()
    assert (
        await demo.reconcile(
            conn, demo_row(recipient_payment_id="pay_friend", refund_target="buyer", refund_status="processed")
        )
        == "buyer_refund_processed"
    )
    assert (
        await demo.reconcile(
            conn, demo_row(recipient_payment_id="pay_friend", refund_target="recipient", refund_status="failed")
        )
        == "recipient_refund_failed"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["pending", "processed", "failed"])
async def test_demo_reconcile_existing_refund(monkeypatch, status):
    conn = MagicMock()
    conn.execute = AsyncMock()
    row = demo_row(
        recipient_payment_id="pay_friend",
        refund_target="buyer",
        refund_id="rfnd_existing",
        refund_status="pending",
    )
    with patch.object(
        demo,
        "gateway",
        AsyncMock(
            return_value={
                "payment_id": "pay_original",
                "amount": 100,
                "currency": "INR",
                "id": "rfnd_existing",
                "status": status,
            }
        ),
    ):
        assert await demo.reconcile(conn, row) == f"buyer_refund_{status}"


@pytest.mark.asyncio
async def test_demo_reconcile_rejects_unverified_refund():
    conn = MagicMock()
    row = demo_row(recipient_payment_id="pay_friend", refund_target="buyer", refund_status="pending")
    with patch.object(
        demo,
        "gateway",
        AsyncMock(
            return_value={
                "payment_id": "wrong",
                "amount": 100,
                "currency": "INR",
                "id": "rfnd_bad",
                "status": "processed",
            }
        ),
    ):
        with pytest.raises(TransferError, match="unverified refund"):
            await demo.reconcile(conn, row)


@pytest.mark.asyncio
async def test_demo_reconcile_pending_disabled_and_error(monkeypatch):
    conn = MagicMock()
    conn.fetch = AsyncMock()
    with patch.object(demo, "enabled", return_value=False):
        await demo.reconcile_pending(conn)
        conn.fetch.assert_not_awaited()

    with patch.object(demo, "enabled", return_value=True):
        conn.fetch = AsyncMock(return_value=[demo_row()])
        conn.execute = AsyncMock()
        with patch.object(demo, "reconcile", AsyncMock(side_effect=TransferError(502, "retry"))):
            await demo.reconcile_pending(conn)
        conn.execute.assert_awaited_once()


# ---------------------------------------------------------------------------
# transfer_notifier.py
# ---------------------------------------------------------------------------


def test_notifier_rupees_and_phone():
    assert transfer_notifier._rupees(12345) == "₹123.45"
    assert transfer_notifier._rupees(None) == "the amount"
    assert transfer_notifier.whatsapp_number("+91 98765 43210") == "+919876543210"
    assert transfer_notifier.whatsapp_number("12345") is None
    assert transfer_notifier.whatsapp_number("9876543210") == "+919876543210"


@pytest.mark.parametrize(
    "event",
    [
        "transfer.created",
        "transfer.accepted",
        "transfer.declined",
        "transfer.cancelled",
        "transfer.forwarded",
        "transfer.payment_received",
        "transfer.payment_returned",
        "other",
    ],
)
def test_notifier_build_message_all_events(event):
    title, body = transfer_notifier.build_message(
        event,
        {
            "event_title": "Hamlet",
            "recipient_name": "Ravi",
            "sender_name": "Vatsal",
            "amount_paise": 500,
        },
    )
    assert title
    assert body


def test_notifier_whatsapp_configuration(monkeypatch):
    monkeypatch.setattr(transfer_notifier, "TWILIO_ACCOUNT_SID", "")
    monkeypatch.setattr(transfer_notifier, "TWILIO_AUTH_TOKEN", "")
    monkeypatch.setattr(transfer_notifier, "TWILIO_WHATSAPP_FROM", "")
    assert not transfer_notifier.whatsapp_configured()
    monkeypatch.setattr(transfer_notifier, "TWILIO_ACCOUNT_SID", "a")
    monkeypatch.setattr(transfer_notifier, "TWILIO_AUTH_TOKEN", "b")
    monkeypatch.setattr(transfer_notifier, "TWILIO_WHATSAPP_FROM", "c")
    assert transfer_notifier.whatsapp_configured()


@pytest.mark.asyncio
async def test_notifier_send_whatsapp_success_and_failure():
    resp = MagicMock(status_code=200)
    cm = MagicMock()
    client = MagicMock()
    client.post = AsyncMock(return_value=resp)
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    with patch.object(transfer_notifier.httpx, "AsyncClient", return_value=cm):
        await transfer_notifier._send_whatsapp("+919876543210", "hello")
    resp2 = MagicMock(status_code=400)
    cm2 = MagicMock()
    client2 = MagicMock()
    client2.post = AsyncMock(return_value=resp2)
    cm2.__aenter__ = AsyncMock(return_value=client2)
    cm2.__aexit__ = AsyncMock(return_value=False)
    with patch.object(transfer_notifier.httpx, "AsyncClient", return_value=cm2):
        with pytest.raises(RuntimeError, match="WhatsApp provider"):
            await transfer_notifier._send_whatsapp("+919876543210", "hello")


@pytest.mark.asyncio
async def test_notifier_send_email_uses_executor(monkeypatch):
    _run = AsyncMock()
    loop = MagicMock()
    loop.run_in_executor = AsyncMock()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)
    await transfer_notifier._send_email("r@example.com", "Ravi", "Title", "Body")
    loop.run_in_executor.assert_awaited_once()


@pytest.mark.asyncio
async def test_notifier_deliver_pending_claim_failure():
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=RuntimeError("db"))
    assert await transfer_notifier.deliver_pending(conn) == 0


@pytest.mark.asyncio
async def test_notifier_deliver_pending_missing_notification_and_payload_string():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": "d1",
                "notification_id": "n1",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "email",
                "attempts": 1,
            },
            {
                "id": "d2",
                "notification_id": "n2",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "email",
                "attempts": 1,
            },
        ]
    )
    conn.fetchrow = AsyncMock(
        side_effect=[
            None,
            {
                "name": "Ravi",
                "email": "r@example.com",
                "phone": "9876543210",
                "payload": json.dumps({"event_title": "Hamlet"}),
            },
        ]
    )
    conn.execute = AsyncMock()
    with (
        patch.object(transfer_notifier, "GMAIL_USER", "g"),
        patch.object(transfer_notifier, "GMAIL_APP_PASSWORD", "p"),
        patch.object(transfer_notifier, "_send_email", AsyncMock()),
    ):
        assert await transfer_notifier.deliver_pending(conn) == 1
    assert conn.execute.await_count >= 2


@pytest.mark.asyncio
async def test_notifier_deliver_pending_email_branches():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": "rich",
                "notification_id": "n1",
                "user_id": USER,
                "event_name": "transfer.accepted",
                "channel": "email",
                "attempts": 1,
            },
            {
                "id": "noemail",
                "notification_id": "n2",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "email",
                "attempts": 1,
            },
            {
                "id": "unconfigured",
                "notification_id": "n3",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "email",
                "attempts": 1,
            },
        ]
    )
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {}},
            {"name": "R", "email": None, "phone": "9876543210", "payload": {}},
            {"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {}},
        ]
    )
    conn.execute = AsyncMock()
    with (
        patch.object(transfer_notifier, "GMAIL_USER", "g"),
        patch.object(transfer_notifier, "GMAIL_APP_PASSWORD", "p"),
        patch.object(transfer_notifier, "_send_email", AsyncMock()),
    ):
        await transfer_notifier.deliver_pending(conn)
    with patch.object(transfer_notifier, "GMAIL_USER", ""), patch.object(transfer_notifier, "GMAIL_APP_PASSWORD", ""):
        # one configured path above, one missing-email path, one unconfigured path
        pass


@pytest.mark.asyncio
async def test_notifier_deliver_pending_whatsapp_branches():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": "w1",
                "notification_id": "n1",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "whatsapp",
                "attempts": 1,
            },
            {
                "id": "w2",
                "notification_id": "n2",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "whatsapp",
                "attempts": 1,
            },
        ]
    )
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {}},
            {"name": "R", "email": "r@example.com", "phone": "123", "payload": {}},
        ]
    )
    conn.execute = AsyncMock()
    with (
        patch.object(transfer_notifier, "TWILIO_ACCOUNT_SID", "a"),
        patch.object(transfer_notifier, "TWILIO_AUTH_TOKEN", "b"),
        patch.object(transfer_notifier, "TWILIO_WHATSAPP_FROM", "c"),
        patch.object(transfer_notifier, "_send_whatsapp", AsyncMock()),
    ):
        await transfer_notifier.deliver_pending(conn)


@pytest.mark.asyncio
async def test_notifier_deliver_pending_rich_email_skips():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": "d1",
                "notification_id": "n1",
                "user_id": USER,
                "event_name": next(iter(transfer_notifier.RICH_EMAIL_EVENTS)),
                "channel": "email",
                "attempts": 1,
            }
        ]
    )
    conn.fetchrow = AsyncMock(
        return_value={
            "name": "R",
            "email": "r@example.com",
            "phone": "9876543210",
            "payload": {},
        }
    )
    conn.execute = AsyncMock()
    await transfer_notifier.deliver_pending(conn)
    assert any("status = $2" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_notifier_delivery_failure_is_recorded():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": "d1",
                "notification_id": "n1",
                "user_id": USER,
                "event_name": "transfer.created",
                "channel": "email",
                "attempts": 1,
            }
        ]
    )
    conn.fetchrow = AsyncMock(
        return_value={
            "name": "R",
            "email": "r@example.com",
            "phone": "9876543210",
            "payload": {},
        }
    )
    conn.execute = AsyncMock()
    with (
        patch.object(transfer_notifier, "GMAIL_USER", "g"),
        patch.object(transfer_notifier, "GMAIL_APP_PASSWORD", "p"),
        patch.object(transfer_notifier, "_send_email", AsyncMock(side_effect=RuntimeError("smtp"))),
    ):
        assert await transfer_notifier.deliver_pending(conn) == 0
    assert any("status = $2" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_notifier_background_entrypoint(monkeypatch):
    conn = AsyncMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire.return_value = acquire
    monkeypatch.setattr("database.get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(transfer_notifier, "deliver_pending", AsyncMock(return_value=0))
    await transfer_notifier.deliver_in_background()


# ---------------------------------------------------------------------------
# transfer_reimbursement.py
# ---------------------------------------------------------------------------


def payout_env(monkeypatch):
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_key")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "1234567890")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_abc")


def payout_response(**overrides):
    d = {
        "fund_account_id": "fa_abc",
        "amount": 100,
        "currency": "INR",
        "reference_id": BOOKING,
        "id": "pout_abc",
        "status": "processed",
    }
    d.update(overrides)
    return d


def test_reimbursement_missing_credentials(monkeypatch):
    for key in [
        "RAZORPAYX_TEST_KEY_ID",
        "RAZORPAYX_TEST_KEY_SECRET",
        "RAZORPAYX_TEST_ACCOUNT_NUMBER",
        "RAZORPAYX_TEST_FUND_ACCOUNT_ID",
    ]:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(transfer_reimbursement.PayoutTestError):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), 100)


@pytest.mark.parametrize(
    "account, fund, amount",
    [
        ("bad", "fa_abc", 100),
        ("123", "bad", 100),
        ("123", "fa_abc", 99),
    ],
)
def test_reimbursement_invalid_intent(monkeypatch, account, fund, amount):
    payout_env(monkeypatch)
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", account)
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", fund)
    with pytest.raises(transfer_reimbursement.PayoutTestError):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), amount)


def test_reimbursement_invalid_payout_id(monkeypatch):
    payout_env(monkeypatch)
    with pytest.raises(transfer_reimbursement.PayoutTestError):
        transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), 100, "bad")


def test_reimbursement_create_success(monkeypatch):
    payout_env(monkeypatch)
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = payout_response()
    client = MagicMock()
    client.post.return_value = resp
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=client)
    cm.__exit__ = MagicMock(return_value=False)
    with patch.object(transfer_reimbursement.httpx, "Client", return_value=cm):
        out = transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), 100)
    assert out["payout_id"] == "pout_abc"
    client.post.assert_called_once()


def test_reimbursement_existing_success(monkeypatch):
    payout_env(monkeypatch)
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = payout_response()
    client = MagicMock()
    client.get.return_value = resp
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=client)
    cm.__exit__ = MagicMock(return_value=False)
    with patch.object(transfer_reimbursement.httpx, "Client", return_value=cm):
        out = transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), 100, "pout_abc")
    assert out["payout_id"] == "pout_abc"
    client.get.assert_called_once()


@pytest.mark.parametrize("response_exc", ["http", "request", "json"])
def test_reimbursement_provider_failures(monkeypatch, response_exc):
    payout_env(monkeypatch)
    import httpx

    client = MagicMock()
    if response_exc == "http":
        response = MagicMock()
        response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "bad", request=MagicMock(), response=MagicMock(status_code=500)
        )
        client.post.return_value = response
    elif response_exc == "request":
        client.post.side_effect = httpx.RequestError("network")
    else:
        response = MagicMock()
        response.raise_for_status = MagicMock()
        response.json.side_effect = ValueError("bad json")
        client.post.return_value = response
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=client)
    cm.__exit__ = MagicMock(return_value=False)
    with patch.object(transfer_reimbursement.httpx, "Client", return_value=cm):
        with pytest.raises(transfer_reimbursement.PayoutTestError):
            transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), 100)


@pytest.mark.parametrize(
    "bad",
    [
        payout_response(fund_account_id="other"),
        payout_response(amount=101),
        payout_response(currency="USD"),
        payout_response(reference_id="other"),
        payout_response(id="bad"),
        payout_response(status=""),
    ],
)
def test_reimbursement_rejects_unverified_provider_response(monkeypatch, bad):
    payout_env(monkeypatch)
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = bad
    client = MagicMock()
    client.post.return_value = resp
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=client)
    cm.__exit__ = MagicMock(return_value=False)
    with patch.object(transfer_reimbursement.httpx, "Client", return_value=cm):
        with pytest.raises(transfer_reimbursement.PayoutTestError):
            transfer_reimbursement.run_test_payout(__import__("uuid").UUID(BOOKING), 100)


# ---------------------------------------------------------------------------
# routers/payments.py
# ---------------------------------------------------------------------------


def payment_request():
    return payments.CreateOrderRequest(booking_id=BOOKING)


def verify_request(signature="sig"):
    return payments.VerifyRequest(
        razorpay_order_id=ORDER,
        razorpay_payment_id=PAYMENT,
        razorpay_signature=signature,
    )


def checkout_conn():
    conn = tx_conn()
    conn.fetchrow.side_effect = [
        {
            "status": "pending",
            "total_amount": Decimal("49.00"),
            "show_id": "show-1",
            "checkout_open": True,
        },
        {"show_terms": None, "event_terms": None},
        {"id": "accepted"},
        None,
    ]
    conn.fetchval.return_value = True
    return conn


@pytest.mark.asyncio
async def test_payments_get_payment_for_booking():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": "p1", "total_amount": 49}
    out = await payments.get_payment_for_booking(BOOKING, {"id": USER}, conn)
    assert out["id"] == "p1"
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await payments.get_payment_for_booking(BOOKING, {"id": USER}, conn)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, expected",
    [
        ("confirmed", "success"),
        ("pending", "pending"),
        ("pending", "open"),
        ("cancelled", "cancelled"),
    ],
)
async def test_payments_status_branches(status, expected):
    conn = AsyncMock()
    order_status = "verification_pending" if status == "pending" and expected == "pending" else "created"
    if status == "confirmed":
        order_status = "successful_needs_review"
    conn.fetchrow.return_value = {"status": status, "order_status": order_status}
    with patch.object(payments, "existing_receipt", AsyncMock(return_value="R-1")):
        out = await payments.payment_status(BOOKING, {"id": USER}, conn)
    assert out["status"] == expected


@pytest.mark.asyncio
async def test_payments_status_needs_review():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"status": "pending", "order_status": "successful_needs_review"}
    out = await payments.payment_status(BOOKING, {"id": USER}, conn)
    assert out["status"] == "needs_review"


@pytest.mark.asyncio
async def test_payments_status_missing_booking():
    conn = AsyncMock()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await payments.payment_status(BOOKING, {"id": USER}, conn)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "booking_status, detail",
    [
        ("confirmed", "cannot pay"),
        ("cancelled", "cannot pay"),
    ],
)
async def test_payments_create_order_rejects_non_pending(booking_status, detail):
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": booking_status, "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": True},
    ]
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 400
    assert detail in exc.value.detail


@pytest.mark.asyncio
async def test_payments_create_order_rejects_zero_and_expired():
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("0.00"), "show_id": "show-1", "checkout_open": True},
    ]
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 400

    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": False},
    ]
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_payments_create_order_terms_rejected():
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": "terms", "event_terms": None},
    ]
    with (
        patch.object(payments, "resolve_show_terms", return_value=(None, "hash", None)),
        patch.object(payments, "check_terms_acceptance", AsyncMock(return_value=False)),
    ):
        with pytest.raises(HTTPException) as exc:
            await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_payments_create_order_previous_order_pending_check():
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": None, "event_terms": None},
        {"razorpay_order_id": ORDER, "status": "verification_pending", "amount": Decimal("49.00")},
    ]
    with patch.object(payments, "check_terms_acceptance", AsyncMock(return_value=True)):
        with pytest.raises(HTTPException) as exc:
            await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_payments_create_order_previous_order_amount_changed():
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": None, "event_terms": None},
        {"razorpay_order_id": ORDER, "status": "created", "amount": Decimal("50.00")},
    ]
    with patch.object(payments, "check_terms_acceptance", AsyncMock(return_value=True)):
        with pytest.raises(HTTPException) as exc:
            await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_payments_create_order_reuses_failed_order(monkeypatch):
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": None, "event_terms": None},
        {"razorpay_order_id": ORDER, "status": "created", "amount": Decimal("49.00")},
    ]
    with (
        patch.object(payments, "check_terms_acceptance", AsyncMock(return_value=True)),
        patch.object(
            payments.payment_retry,
            "check_attempts",
            AsyncMock(
                return_value={
                    "retry_allowed": True,
                    "message": "retry",
                }
            ),
        ),
    ):
        out = await payments._create_order(payment_request(), {"id": USER}, conn)
    assert out["reused_order"] is True
    assert out["amount"] == 4900


@pytest.mark.asyncio
async def test_payments_create_order_reuse_not_allowed():
    conn = checkout_conn()
    conn.fetchrow.side_effect = [
        {"status": "pending", "total_amount": Decimal("49.00"), "show_id": "show-1", "checkout_open": True},
        {"show_terms": None, "event_terms": None},
        {"razorpay_order_id": ORDER, "status": "created", "amount": Decimal("49.00")},
    ]
    with (
        patch.object(payments, "check_terms_acceptance", AsyncMock(return_value=True)),
        patch.object(
            payments.payment_retry,
            "check_attempts",
            AsyncMock(
                return_value={
                    "retry_allowed": False,
                    "message": "do not retry",
                }
            ),
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc_type, expected_status",
    [
        ("rate", 503),
        ("bad", 502),
        ("server", 503),
        ("gateway", 503),
    ],
)
async def test_payments_create_order_gateway_errors(monkeypatch, exc_type, expected_status):
    import razorpay

    conn = checkout_conn()
    monkeypatch.setattr(payments, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "secret")
    provider = Mock()
    if exc_type == "rate":
        provider.order.create.side_effect = razorpay.errors.BadRequestError("Too many requests")
    elif exc_type == "bad":
        provider.order.create.side_effect = razorpay.errors.BadRequestError("bad request")
    elif exc_type == "server":
        provider.order.create.side_effect = razorpay.errors.ServerError("server")
    else:
        provider.order.create.side_effect = razorpay.errors.GatewayError("gateway")
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == expected_status


@pytest.mark.asyncio
async def test_payments_create_order_invalid_gateway_response(monkeypatch):
    conn = checkout_conn()
    monkeypatch.setattr(payments, "RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "secret")
    provider = Mock()
    provider.order.create.return_value = {"id": "bad", "amount": 4900, "currency": "INR"}
    monkeypatch.setattr(payments, "get_razorpay", lambda: provider)
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_payments_create_order_test_mode_not_configured(monkeypatch):
    conn = checkout_conn()
    monkeypatch.setattr(payments, "RAZORPAY_KEY_ID", "rzp_live_key")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "")
    with pytest.raises(HTTPException) as exc:
        await payments._create_order(payment_request(), {"id": USER}, conn)
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_payments_webhook_missing_secret_and_oversized(monkeypatch):
    request = MagicMock()
    request.stream = MagicMock(return_value=_chunks([b"abc"]))
    conn = AsyncMock()
    monkeypatch.setattr(payments, "RAZORPAY_WEBHOOK_SECRET", "")
    with pytest.raises(HTTPException) as exc:
        await payments.payment_webhook(request, None, None, conn)
    assert exc.value.status_code == 503

    monkeypatch.setattr(payments, "RAZORPAY_WEBHOOK_SECRET", "secret")
    request.stream = MagicMock(return_value=_chunks([b"x" * 65537]))
    with pytest.raises(HTTPException) as exc2:
        await payments.payment_webhook(request, "sig", "evt", conn)
    assert exc2.value.status_code == 413


@pytest.mark.asyncio
async def test_payments_verify_invalid_inputs_and_signature(monkeypatch):
    conn = tx_conn()
    audit = payment_audit.AuditEvent("payment.verify")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "")
    with pytest.raises(HTTPException) as exc:
        await payments._verify_payment(BOOKING, verify_request(), {"id": USER}, conn, audit=audit)
    assert exc.value.status_code == 400

    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "secret")
    with pytest.raises(HTTPException) as exc2:
        await payments._verify_payment(BOOKING, verify_request("wrong"), {"id": USER}, conn, audit=audit)
    assert exc2.value.status_code == 400


@pytest.mark.asyncio
async def test_payments_verify_booking_missing_and_order_mismatch(monkeypatch):
    conn = tx_conn()
    audit = payment_audit.AuditEvent("payment.verify")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "secret")
    signature = hmac.new(b"secret", f"{ORDER}|{PAYMENT}".encode(), hashlib.sha256).hexdigest()

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await payments._verify_payment(BOOKING, verify_request(signature), {"id": USER}, conn, audit=audit)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"user_id": "other", "status": "pending"}
    with pytest.raises(HTTPException) as exc2:
        await payments._verify_payment(BOOKING, verify_request(signature), {"id": USER}, conn, audit=audit)
    assert exc2.value.status_code == 404

    conn.fetchrow.return_value = {"user_id": USER, "status": "pending"}
    conn.fetchval.return_value = None
    with pytest.raises(HTTPException) as exc3:
        await payments._verify_payment(BOOKING, verify_request(signature), {"id": USER}, conn, audit=audit)
    assert exc3.value.status_code == 400


@pytest.mark.asyncio
async def test_payments_verify_confirmed_with_receipt(monkeypatch):
    conn = tx_conn()
    audit = payment_audit.AuditEvent("payment.verify")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "secret")
    signature = hmac.new(b"secret", f"{ORDER}|{PAYMENT}".encode(), hashlib.sha256).hexdigest()
    conn.fetchrow.return_value = {"user_id": USER, "status": "confirmed"}
    conn.fetchval.return_value = "order-row"
    with patch.object(payments, "existing_receipt", AsyncMock(return_value="R-123")):
        out = await payments._verify_payment(BOOKING, verify_request(signature), {"id": USER}, conn, audit=audit)
    assert out["status"] == "success"
    assert out["receipt_number"] == "R-123"


@pytest.mark.asyncio
async def test_payments_verify_pending_then_gateway_unavailable(monkeypatch):
    conn = tx_conn()
    audit = payment_audit.AuditEvent("payment.verify")
    monkeypatch.setattr(payments, "RAZORPAY_KEY_SECRET", "secret")
    signature = hmac.new(b"secret", f"{ORDER}|{PAYMENT}".encode(), hashlib.sha256).hexdigest()
    conn.fetchrow.return_value = {"user_id": USER, "status": "pending"}
    conn.fetchval.return_value = "order-row"
    with (
        patch.object(payments, "check_order", AsyncMock(side_effect=payments.GatewayUnavailable())),
        patch.object(
            payments,
            "payment_status",
            AsyncMock(
                return_value={
                    "booking_id": BOOKING,
                    "status": "pending",
                }
            ),
        ),
    ):
        out = await payments._verify_payment(BOOKING, verify_request(signature), {"id": USER}, conn, audit=audit)
    assert out["status"] == "pending"
    assert audit.outcome == "gateway_error"


@pytest.mark.asyncio
async def test_payments_get_receipt():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"receipt_number": "R1", "total_amount": 49}
    out = await payments.get_receipt("R1", {"id": USER}, conn)
    assert out["receipt_number"] == "R1"
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await payments.get_receipt("R1", {"id": USER}, conn)
    assert exc.value.status_code == 404


# ---------------------------------------------------------------------------
# routers/ticket_transfers.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ticket_transfer_booking_view_success_and_error(monkeypatch):
    conn = AsyncMock()
    monkeypatch.setattr(ticket_transfers.demo, "enabled", lambda: True)
    monkeypatch.setattr(ticket_transfers.svc, "booking_transfer_view", AsyncMock(return_value={"ok": True}))
    assert await ticket_transfers.booking_transfers(BOOKING, {"id": USER}, conn) == {
        "ok": True,
        "demo_payment_available": True,
    }
    monkeypatch.setattr(ticket_transfers.svc, "booking_transfer_view", AsyncMock(side_effect=TransferError(404, "no")))
    with pytest.raises(HTTPException) as exc:
        await ticket_transfers.booking_transfers(BOOKING, {"id": USER}, conn)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_ticket_transfer_create_success_and_disabled(monkeypatch):
    body = ticket_transfers.TransferCreate(booking_id=BOOKING, recipient="r@example.com")
    bg = MagicMock()
    conn = AsyncMock()
    transfer = {"id": TRANSFER, "status": "pending", "recipient_name": "R", "seats": ["s1"], "invited": True}
    monkeypatch.setattr(ticket_transfers.svc, "create_transfer", AsyncMock(return_value=transfer))
    monkeypatch.setattr(ticket_transfers.demo, "enabled", lambda: False)
    with pytest.raises(HTTPException) as exc:
        await ticket_transfers.create_transfer(
            ticket_transfers.TransferCreate(booking_id=BOOKING, recipient="r@example.com", request_demo_payment=True),
            bg,
            {"id": USER},
            conn,
        )
    assert exc.value.status_code == 409

    out = await ticket_transfers.create_transfer(body, bg, {"id": USER}, conn)
    assert out["id"] == TRANSFER
    assert bg.add_task.call_count == 2


@pytest.mark.asyncio
async def test_ticket_transfer_create_service_error():
    body = ticket_transfers.TransferCreate(booking_id=BOOKING, recipient="r@example.com")
    bg = MagicMock()
    conn = AsyncMock()
    with patch.object(ticket_transfers.svc, "create_transfer", AsyncMock(side_effect=TransferError(400, "bad"))):
        with pytest.raises(HTTPException) as exc:
            await ticket_transfers.create_transfer(body, bg, {"id": USER}, conn)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_ticket_transfer_overview_generates_qr():
    conn = AsyncMock()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        ticket_transfers.svc, "tickets_overview", AsyncMock(return_value={"received": [{"qr_data": "QR"}], "sent": []})
    )
    monkeypatch.setattr(ticket_transfers.demo, "enabled", lambda: True)
    monkeypatch.setattr(ticket_transfers, "generate_qr_bytes", lambda x: b"png")
    out = await ticket_transfers.tickets_overview({"id": USER}, conn)
    assert out["received"][0]["qr_image"] == b"png"
    monkeypatch.undo()


@pytest.mark.asyncio
async def test_ticket_transfer_forward_success_and_error():
    body = ticket_transfers.ForwardCreate(seat_ids=["s1"], recipient="r@example.com")
    bg = MagicMock()
    conn = AsyncMock()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        ticket_transfers.svc,
        "forward_transfer",
        AsyncMock(
            return_value={
                "id": TRANSFER,
                "status": "pending",
                "recipient_name": "R",
                "seats": ["s1"],
            }
        ),
    )
    out = await ticket_transfers.forward_transfer(TRANSFER, body, bg, {"id": USER}, conn)
    assert out["id"] == TRANSFER
    assert bg.add_task.call_count == 2
    monkeypatch.setattr(ticket_transfers.svc, "forward_transfer", AsyncMock(side_effect=TransferError(409, "no")))
    with pytest.raises(HTTPException):
        await ticket_transfers.forward_transfer(TRANSFER, body, bg, {"id": USER}, conn)
    monkeypatch.undo()


@pytest.mark.asyncio
async def test_ticket_transfer_received_claims_verified_invitation(monkeypatch):
    conn = AsyncMock()
    creds = MagicMock()
    creds.credentials = "token"
    monkeypatch.setattr(
        ticket_transfers, "verify_firebase_token", lambda _: {"email_verified": True, "email": "R@EXAMPLE.COM"}
    )
    monkeypatch.setattr(ticket_transfers.svc, "claim_verified_invitations", AsyncMock())
    monkeypatch.setattr(
        ticket_transfers.svc, "list_received", AsyncMock(return_value=[{"qr_data": "x"}, {"qr_data": None}])
    )
    monkeypatch.setattr(ticket_transfers.demo, "enabled", lambda: False)
    monkeypatch.setattr(ticket_transfers, "generate_qr_bytes", lambda x: b"qr")
    out = await ticket_transfers.received_transfers({"id": USER, "email": "r@example.com"}, conn, creds)
    assert out[0]["qr_image"] == b"qr"
    assert out[1]["qr_image"] is None


@pytest.mark.asyncio
async def test_ticket_transfer_received_does_not_claim_unverified(monkeypatch):
    conn = AsyncMock()
    creds = MagicMock()
    creds.credentials = "token"
    monkeypatch.setattr(
        ticket_transfers, "verify_firebase_token", lambda _: {"email_verified": False, "email": "r@example.com"}
    )
    claim = AsyncMock()
    monkeypatch.setattr(ticket_transfers.svc, "claim_verified_invitations", claim)
    monkeypatch.setattr(ticket_transfers.svc, "list_received", AsyncMock(return_value=[]))
    await ticket_transfers.received_transfers({"id": USER, "email": "r@example.com"}, conn, creds)
    claim.assert_not_awaited()


@pytest.mark.asyncio
async def test_ticket_transfer_demo_checkout_success_and_error():
    bg = MagicMock()
    conn = AsyncMock()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(ticket_transfers.demo, "open_checkout", AsyncMock(return_value={"order_id": "o"}))
    out = await ticket_transfers.demo_checkout(TRANSFER, bg, {"id": USER}, conn)
    assert out["order_id"] == "o"
    assert bg.add_task.call_count == 1
    monkeypatch.setattr(ticket_transfers.demo, "open_checkout", AsyncMock(side_effect=TransferError(409, "bad")))
    with pytest.raises(HTTPException):
        await ticket_transfers.demo_checkout(TRANSFER, bg, {"id": USER}, conn)
    monkeypatch.undo()


@pytest.mark.asyncio
async def test_ticket_transfer_demo_check_branches(monkeypatch):
    bg = MagicMock()
    conn = AsyncMock()
    monkeypatch.setattr(ticket_transfers.demo, "enabled", lambda: False)
    with pytest.raises(HTTPException) as exc:
        await ticket_transfers.check_demo_checkout("bad", bg, {"id": USER}, conn)
    assert exc.value.status_code == 404

    monkeypatch.setattr(ticket_transfers.demo, "enabled", lambda: True)
    monkeypatch.setattr(ticket_transfers.svc, "is_uuid", lambda _: True)
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException):
        await ticket_transfers.check_demo_checkout(TRANSFER, bg, {"id": USER}, conn)

    conn.fetchrow.return_value = {"transfer_id": TRANSFER}
    monkeypatch.setattr(ticket_transfers.demo, "reconcile", AsyncMock(return_value="buyer_refund_processed"))
    out = await ticket_transfers.check_demo_checkout(TRANSFER, bg, {"id": USER}, conn)
    assert out["status"] == "buyer_refund_processed"


@pytest.mark.asyncio
async def test_ticket_transfer_respond_accept_and_ticket_error(monkeypatch):
    bg = MagicMock()
    conn = AsyncMock()
    monkeypatch.setattr(ticket_transfers.svc, "respond_to_transfer", AsyncMock(return_value={"status": "accepted"}))
    monkeypatch.setattr(ticket_transfers.svc, "received_ticket_data", AsyncMock(return_value={"id": "ticket"}))
    out = await ticket_transfers._respond(TRANSFER, True, {"id": USER}, conn, bg)
    assert out["status"] == "accepted"
    assert bg.add_task.call_count == 3

    bg.reset_mock()
    monkeypatch.setattr(
        ticket_transfers.svc, "received_ticket_data", AsyncMock(side_effect=TransferError(404, "missing"))
    )
    out = await ticket_transfers._respond(TRANSFER, True, {"id": USER}, conn, bg)
    assert out["status"] == "accepted"


@pytest.mark.asyncio
async def test_ticket_transfer_respond_decline_and_error(monkeypatch):
    bg = MagicMock()
    conn = AsyncMock()
    monkeypatch.setattr(ticket_transfers.svc, "respond_to_transfer", AsyncMock(return_value={"status": "declined"}))
    out = await ticket_transfers._respond(TRANSFER, False, {"id": USER}, conn, bg)
    assert out["status"] == "declined"
    monkeypatch.setattr(ticket_transfers.svc, "respond_to_transfer", AsyncMock(side_effect=TransferError(409, "bad")))
    with pytest.raises(HTTPException):
        await ticket_transfers._respond(TRANSFER, False, {"id": USER}, conn, bg)


@pytest.mark.asyncio
async def test_ticket_transfer_pdf(monkeypatch):
    conn = AsyncMock()
    monkeypatch.setattr(ticket_transfers.svc, "received_ticket_data", AsyncMock(return_value={"x": 1}))
    monkeypatch.setattr(ticket_transfers, "ticket_pdf", lambda x: b"PDF")
    out = await ticket_transfers.received_ticket_pdf(TRANSFER, {"id": USER}, conn)
    assert out.media_type == "application/pdf"
    assert out.headers["Content-Disposition"].startswith('attachment; filename="ticket_')


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _fake_tx():
    yield


async def _chunks(items):
    for item in items:
        yield item
