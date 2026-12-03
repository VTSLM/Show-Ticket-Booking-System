"""NFR-01: append-only payment audit trail with sanitized request/response details."""
import asyncio
import os
import pathlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlparse

import pytest
from fastapi import HTTPException

from routers import payments
from services import payment_audit
from services.payment_audit import AuditEvent, audited, sanitize

BOOKING_ID = "11111111-2222-3333-4444-555555555555"
USER = {"id": "270baccb-3b2a-45ae-a3ad-75aa64426d66"}
# Captured at import, before the autouse fixture swaps it for an in-memory writer.
_REAL_WRITE = payment_audit._write


def test_sanitize_removes_card_data_credentials_signatures_and_personal_data():
    raw = {
        "razorpay_signature": "abc",
        "razorpay_payment_id": "pay_1",
        "key_secret": "s3cret",
        "card": {"number": "4111111111111111", "cvv": "123"},
        "email": "a@b.com",
        "contact": "+919999999999",
        "vpa": "user@upi",
        "amount": 50000,
        "currency": "INR",
        "notes": {"booking_id": BOOKING_ID},
        "status": "captured",
    }
    out = sanitize(raw)
    for key in ("razorpay_signature", "key_secret", "card", "email", "contact", "vpa"):
        assert out[key] == payment_audit.REDACTED
    assert out["razorpay_payment_id"] == "pay_1"
    assert out["amount"] == 50000 and out["currency"] == "INR" and out["status"] == "captured"
    assert out["notes"] == {"booking_id": BOOKING_ID}
    assert "4111" not in str(out) and "s3cret" not in str(out)


def test_sanitize_bounds_size():
    out = sanitize({"description": "x" * 5000, "items": list(range(500))})
    assert len(out["description"]) < 400
    assert len(out["items"]) == 51


def test_audited_records_success_with_timing(audit_rows):
    async def run():
        async with audited(AuditEvent("payment.verify", booking_id=BOOKING_ID)) as ev:
            ev.gateway_payment_id = "pay_1"

    asyncio.run(run())
    (row,) = audit_rows
    assert row.outcome == "success" and row.gateway_payment_id == "pay_1"
    assert row.duration_ms is not None and row.duration_ms >= 0


@pytest.mark.parametrize(
    "exc, outcome",
    [
        (HTTPException(status_code=400, detail="Invalid payment signature"), "rejected"),
        (HTTPException(status_code=503, detail="Razorpay down"), "gateway_error"),
        (TimeoutError("read timed out"), "gateway_error"),
        (KeyError("boom"), "app_error"),
    ],
)
def test_audited_classifies_failures(audit_rows, exc, outcome):
    async def run():
        async with audited(AuditEvent("payment.verify")):
            raise exc

    with pytest.raises(type(exc)):
        asyncio.run(run())
    assert audit_rows[0].outcome == outcome
    assert audit_rows[0].error


def test_audit_write_failure_never_breaks_payment(monkeypatch):
    async def broken(_event):
        raise ConnectionError("db down")

    monkeypatch.setattr(payment_audit, "_write", broken)
    asyncio.run(payment_audit.record(AuditEvent("payment.verify")))  # no exception


def test_rejected_verification_is_audited_even_though_it_rolls_back(audit_rows):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"user_id": USER["id"], "status": "pending"})
    conn.fetchval = AsyncMock(return_value="order-row")
    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=None)
    tx.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=tx)
    req = payments.VerifyRequest(razorpay_order_id="order_1", razorpay_payment_id="pay_1", razorpay_signature="bad")

    with pytest.raises(HTTPException):
        asyncio.run(payments.verify_payment(BOOKING_ID, req, USER, conn))

    (row,) = audit_rows
    assert row.operation == "payment.verify" and row.outcome == "rejected"
    assert row.gateway_order_id == "order_1" and row.gateway_payment_id == "pay_1"
    assert "bad" not in str(row.request)  # the signature itself is never stored


def test_rows_are_queued_and_written_on_the_writers_own_connection(monkeypatch):
    """The request's pooled connection is never asked for; a separate writer inserts batches."""
    conn = MagicMock()
    conn.executemany = AsyncMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    writer_pool = SimpleNamespace(acquire=MagicMock(return_value=acquire), close=AsyncMock())
    monkeypatch.setattr(payment_audit, "_get_writer_pool", AsyncMock(return_value=writer_pool))
    monkeypatch.setattr(payment_audit, "_write", _REAL_WRITE)

    async def run():
        for n in range(3):
            await payment_audit.record(AuditEvent("payment.verify", booking_id=BOOKING_ID, request={"email": f"x{n}@y"}))
        await payment_audit.close()

    asyncio.run(run())
    rows = [r for call in conn.executemany.await_args_list for r in call.args[1]]
    assert "INSERT INTO payment_audit_log" in conn.executemany.await_args.args[0]
    assert len(rows) == 3 and rows[0][3] == BOOKING_ID
    assert "@y" not in str(rows)


# ── Database-level check: runs only against a local/CI Postgres (never the shared DB) ──

def _local_database_url():
    url = os.getenv("DATABASE_URL", "")
    host = urlparse(url).hostname or ""
    return url if host in ("localhost", "127.0.0.1") else None


@pytest.mark.skipif(not _local_database_url(), reason="needs a local Postgres with migrations applied (CI)")
def test_audit_rows_cannot_be_edited_or_deleted():
    import asyncpg

    async def run():
        conn = await asyncpg.connect(_local_database_url())
        try:
            tx = conn.transaction()
            await tx.start()
            try:
                row_id = await conn.fetchval(
                    "INSERT INTO payment_audit_log (operation, source, outcome) VALUES ('test', 'api', 'success') RETURNING id"
                )
                for sql in (
                    "UPDATE payment_audit_log SET outcome = 'app_error' WHERE id = $1",
                    "DELETE FROM payment_audit_log WHERE id = $1",
                ):
                    with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
                        async with conn.transaction():  # savepoint, rolled back on the error
                            await conn.execute(sql, row_id)
                with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
                    async with conn.transaction():
                        await conn.execute("TRUNCATE payment_audit_log")
                # The retention purge leaves recent rows alone.
                assert await conn.fetchval("SELECT purge_payment_audit_log()") == 0
                assert await conn.fetchval("SELECT count(*) FROM payment_audit_log WHERE id = $1", row_id) == 1
            finally:
                await tx.rollback()
        finally:
            await conn.close()

    asyncio.run(run())


def test_migration_declares_append_only_triggers():
    sql = (pathlib.Path(__file__).resolve().parents[2] / "database/migrations/0043_payment_audit_log.sql").read_text()
    assert "BEFORE UPDATE OR DELETE ON public.payment_audit_log" in sql
    assert "BEFORE TRUNCATE ON public.payment_audit_log" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
