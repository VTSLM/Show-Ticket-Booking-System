"""Append-only payment audit trail (payment gateway NFR-01).

Every payment operation writes one row to ``payment_audit_log`` with sanitized
request and response details. Rows are queued and written by a background task on
its own connection, so a failed checkout that rolls back its transaction is still
recorded, a busy connection pool is never asked for a second connection, and an
audit failure never breaks a payment.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional


logger = logging.getLogger(__name__)

RETENTION_YEARS = 8
OUTCOMES = ("success", "pending", "rejected", "gateway_error", "app_error")
SOURCES = ("api", "webhook", "gateway", "admin", "job")

# Keys whose values never reach the log (card data, credentials, signatures, personal data).
_SENSITIVE_PARTS = (
    "signature", "secret", "password", "token", "authorization", "auth", "cookie",
    "card", "cvv", "cvc", "expiry", "pan", "account_number", "ifsc", "vpa", "upi",
    "email", "contact", "phone", "mobile", "name", "address", "customer", "otp", "key",
)
# Identifiers and amounts that are safe and useful, even if they contain a word above.
_ALLOWED_KEYS = {
    "id", "entity", "event", "status", "amount", "amount_paise", "amount_refunded", "currency",
    "order_id", "payment_id", "refund_id", "settlement_id", "booking_id", "receipt", "method",
    "error_code", "error_description", "error_reason", "error_source", "error_step",
    "fee", "tax", "utr", "created_at", "captured", "count", "attempts", "speed_processed",
    "refund_status", "description", "notes", "from", "to", "skip", "year", "month", "day",
}
_MAX_STRING = 300
_MAX_ITEMS = 50
_MAX_DEPTH = 5
REDACTED = "[redacted]"


def _is_sensitive(key: str) -> bool:
    k = key.lower()
    if k in _ALLOWED_KEYS or k.startswith("razorpay_") and k.endswith(("_id",)):
        return False
    return any(part in k for part in _SENSITIVE_PARTS)


def sanitize(value: Any, depth: int = 0) -> Any:
    """Copy ``value`` keeping only data that is safe to store in the audit log."""
    if depth > _MAX_DEPTH:
        return "[truncated]"
    if isinstance(value, dict):
        out = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= _MAX_ITEMS:
                out["_truncated"] = True
                break
            key = str(k)
            out[key] = REDACTED if _is_sensitive(key) else sanitize(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        items = [sanitize(v, depth + 1) for v in list(value)[:_MAX_ITEMS]]
        if len(value) > _MAX_ITEMS:
            items.append("[truncated]")
        return items
    if isinstance(value, str):
        return value if len(value) <= _MAX_STRING else value[:_MAX_STRING] + "…"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:_MAX_STRING]


@dataclass
class AuditEvent:
    operation: str
    source: str = "api"
    outcome: str = "success"
    booking_id: Optional[str] = None
    actor_user_id: Optional[str] = None
    gateway_order_id: Optional[str] = None
    gateway_payment_id: Optional[str] = None
    gateway_refund_id: Optional[str] = None
    gateway_settlement_id: Optional[str] = None
    gateway_event_id: Optional[str] = None
    amount_paise: Optional[int] = None
    currency: Optional[str] = None
    http_status: Optional[int] = None
    duration_ms: Optional[int] = None
    request: dict = field(default_factory=dict)
    response: dict = field(default_factory=dict)
    error: Optional[str] = None


_INSERT_SQL = """
    INSERT INTO payment_audit_log (
        operation, source, outcome, booking_id, actor_user_id,
        gateway_order_id, gateway_payment_id, gateway_refund_id, gateway_settlement_id,
        gateway_event_id, amount_paise, currency, http_status, duration_ms,
        request, response, error
    ) VALUES ($1, $2, $3, $4::uuid, $5::uuid, $6, $7, $8, $9, $10, $11, $12, $13, $14,
              $15::jsonb, $16::jsonb, $17)
"""


def _uuid_or_none(value: Optional[str]) -> Optional[str]:
    from services.ticket_transfer import is_uuid

    return str(value) if value and is_uuid(str(value)) else None


def _row(event: AuditEvent) -> tuple:
    return (
        event.operation,
        event.source,
        event.outcome,
        _uuid_or_none(event.booking_id),
        _uuid_or_none(event.actor_user_id),
        event.gateway_order_id,
        event.gateway_payment_id,
        event.gateway_refund_id,
        event.gateway_settlement_id,
        event.gateway_event_id,
        event.amount_paise,
        event.currency,
        event.http_status,
        event.duration_ms,
        json.dumps(sanitize(event.request)),
        json.dumps(sanitize(event.response)),
        (event.error or "")[:_MAX_STRING] or None,
    )


# Rows are queued and written by one background task on its own connection.
# A payment request already holds a pooled connection; taking a second one per
# audit row starved the pool under load (50 concurrent checkouts).
_QUEUE_MAX = 10_000
_BATCH = 200
_queue: Optional[asyncio.Queue] = None
_worker: Optional[asyncio.Task] = None
_writer_pool = None


async def _get_writer_pool():
    global _writer_pool
    if _writer_pool is None:
        from database import _get_ssl_context, _parse_database_url
        import asyncpg

        _writer_pool = await asyncpg.create_pool(
            **_parse_database_url(), min_size=1, max_size=1, ssl=_get_ssl_context()
        )
    return _writer_pool


async def _insert(conn, events: list[AuditEvent]) -> None:
    await conn.executemany(_INSERT_SQL, [_row(e) for e in events])


async def _drain() -> None:
    assert _queue is not None
    while True:
        batch = [await _queue.get()]
        while len(batch) < _BATCH and not _queue.empty():
            batch.append(_queue.get_nowait())
        try:
            pool = await _get_writer_pool()
            async with pool.acquire() as conn:
                await _insert(conn, batch)
        except Exception:
            logger.exception("Could not write %d payment audit rows", len(batch))
        finally:
            for _ in batch:
                _queue.task_done()


async def _write(event: AuditEvent) -> None:
    """Queue one row for the background writer (returns immediately)."""
    global _queue, _worker
    loop = asyncio.get_running_loop()
    if _queue is None or _worker is None or _worker.done() or _worker.get_loop() is not loop:
        _queue = asyncio.Queue(maxsize=_QUEUE_MAX)
        _worker = loop.create_task(_drain())
    try:
        _queue.put_nowait(event)
    except asyncio.QueueFull:
        logger.error("Payment audit queue full; dropping %s", event.operation)


async def flush(timeout: float = 10) -> None:
    """Wait until queued rows are written (used at shutdown and by tests/scripts)."""
    if _queue is not None:
        await asyncio.wait_for(_queue.join(), timeout)


async def close() -> None:
    global _worker, _writer_pool, _queue
    try:
        await flush()
    except Exception:
        logger.warning("Payment audit rows were still queued at shutdown")
    if _worker is not None:
        _worker.cancel()
    if _writer_pool is not None:
        await _writer_pool.close()
    _worker = _writer_pool = _queue = None


async def record(event: AuditEvent) -> None:
    """Write one audit row. Never raises: a logging problem must not block a payment."""
    if event.outcome not in OUTCOMES:
        event.outcome = "app_error"
    if event.source not in SOURCES:
        event.source = "api"
    try:
        await _write(event)
    except Exception:
        logger.exception("Could not write payment audit row for %s", event.operation)


def classify_exception(exc: BaseException) -> str:
    """Tell gateway failures apart from our own (used by the availability report)."""
    try:
        import razorpay
        from requests.exceptions import RequestException

        gateway_errors: tuple = (
            razorpay.errors.ServerError,
            razorpay.errors.GatewayError,
            razorpay.errors.BadRequestError,
            RequestException,
            TimeoutError,
        )
    except Exception:  # pragma: no cover - razorpay is a hard dependency
        gateway_errors = (TimeoutError,)
    return "gateway_error" if isinstance(exc, gateway_errors) else "app_error"


@asynccontextmanager
async def audited(event: AuditEvent) -> AsyncIterator[AuditEvent]:
    """Time a block and record it; the block may fill in ``event`` as it goes.

    An HTTPException with a 4xx status is recorded as ``rejected``; any other
    exception as ``gateway_error`` or ``app_error``. The exception is re-raised.
    """
    started = time.perf_counter()
    try:
        yield event
    except BaseException as exc:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            event.http_status = status
        if isinstance(status, int) and 400 <= status < 500:
            event.outcome = "rejected"
        elif isinstance(status, int) and status in (502, 503, 504):
            event.outcome = "gateway_error"
        elif event.outcome in ("success", "pending"):
            cause = exc.__cause__ or exc
            event.outcome = classify_exception(cause)
        event.error = str(getattr(exc, "detail", None) or exc)
        raise
    finally:
        event.duration_ms = int((time.perf_counter() - started) * 1000)
        await record(event)
