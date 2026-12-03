"""FR-09: refund tracking uses one status mapping in the customer and admin views."""
import json
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from routers import bookings, cancellations
from services import refund_status as rs

BOOKING_ID = "11111111-2222-3333-4444-555555555555"
USER_ID = "270baccb-3b2a-45ae-a3ad-75aa64426d66"
ADMIN = {"id": "admin-1", "role": "admin"}


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("REFUNDED", "refunded"),
        ("PROCESSED", "refunded"),
        ("processed", "refunded"),
        ("PENDING", "pending"),
        ("PROCESSING", "pending"),
        ("initiated", "pending"),
        ("retry_scheduled", "pending"),
        ("REFUND_FAILED", "failed"),
        ("FAILED", "failed"),
        ("NOT_APPLICABLE", "not_applicable"),
        ("non_refundable", "not_applicable"),
        (None, "not_applicable"),
        ("", "not_applicable"),
    ],
)
def test_every_known_spelling_maps_to_one_state(raw, expected):
    assert rs.normalize(raw) == expected


def test_completed_filter_matches_refunded_and_processed_rows():
    values = rs.raw_values_for("refunded")
    assert "REFUNDED" in values and "PROCESSED" in values
    # The old admin dropdown value still works.
    assert rs.raw_values_for("PROCESSED") == values


def test_with_status_fields_adds_label():
    row = rs.with_status_fields({"refund_status": "REFUNDED"})
    assert row["refund_status"] == "refunded"
    assert row["refund_status_label"] == "Refunded"


@pytest.mark.asyncio
async def test_admin_completed_filter_queries_refunded_rows():
    conn = AsyncMock()
    conn.fetch.return_value = [{"booking_id": BOOKING_ID, "refund_status": "REFUNDED", "detailed_refund_status": "PROCESSED"}]

    res = await cancellations.list_admin_cancellations(search=None, refund_status="refunded", current_admin=ADMIN, conn=conn)

    sql, values = conn.fetch.call_args.args
    assert "= ANY($1::text[])" in sql
    assert {"REFUNDED", "PROCESSED"} <= set(values)
    assert res[0]["refund_status"] == "refunded"
    assert res[0]["detailed_refund_status"] == "refunded"


@pytest.mark.asyncio
async def test_customer_booking_list_uses_same_states():
    conn = AsyncMock()
    conn.fetch.return_value = [
        {"id": "b1", "status": "cancelled", "refund_status": "REFUNDED"},
        {"id": "b2", "status": "cancelled", "refund_status": "REFUND_FAILED"},
        {"id": "b3", "status": "confirmed", "refund_status": "NOT_APPLICABLE"},
    ]
    rows = await bookings.list_my_bookings(current_user={"id": USER_ID}, conn=conn)
    assert [r["refund_status"] for r in rows] == ["refunded", "failed", "not_applicable"]


def _webhook_request(event: str, refund_id: str = "rfnd_1", payment_id: str = "pay_1"):
    body = {"event": event, "payload": {"refund": {"entity": {"id": refund_id, "payment_id": payment_id}}}}
    req = Mock()
    req.body = AsyncMock(return_value=json.dumps(body).encode())
    return req


def _refund_row(status: str = "PENDING"):
    return {
        "id": "refund-row-1",
        "booking_id": BOOKING_ID,
        "user_id": USER_ID,
        "payment_id": "payment-row-1",
        "amount": Decimal("500.00"),
        "status": status,
        "event_title": "Concert",
        "user_email": "u@example.com",
        "user_name": "U",
    }


@pytest.fixture
def webhook_env(monkeypatch):
    monkeypatch.setattr(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret")
    monkeypatch.setattr(cancellations, "verify_razorpay_webhook_signature", lambda *a: True)
    monkeypatch.setattr(cancellations, "create_notification", AsyncMock())
    monkeypatch.setattr(cancellations, "notify_admins", AsyncMock())
    email = AsyncMock()
    monkeypatch.setattr(cancellations, "send_refund_status_email", email)
    return email


@pytest.mark.asyncio
async def test_webhook_reads_event_title_from_events_not_bookings(webhook_env):
    conn = AsyncMock()
    conn.fetchrow.return_value = _refund_row()

    res = await cancellations.razorpay_refund_webhook(_webhook_request("refund.processed"), "sig", conn)

    sql = conn.fetchrow.call_args.args[0]
    assert "b.event_title" not in sql
    assert "e.title AS event_title" in sql
    assert res["status"] == "success"
    assert webhook_env.await_args.args[3] == "Concert"


@pytest.mark.asyncio
async def test_processed_webhook_updates_refund_booking_and_payment(webhook_env):
    conn = AsyncMock()
    conn.fetchrow.return_value = _refund_row()

    await cancellations.razorpay_refund_webhook(_webhook_request("refund.processed"), "sig", conn)

    sql = " ".join(c.args[0] for c in conn.execute.await_args_list)
    assert "SET status = 'PROCESSED'" in sql
    assert "refund_status = 'REFUNDED'" in sql
    assert "UPDATE payments" in sql and "status = 'refunded'" in sql


@pytest.mark.asyncio
async def test_repeated_processed_webhook_is_a_no_op(webhook_env):
    conn = AsyncMock()
    conn.fetchrow.return_value = _refund_row(status="PROCESSED")

    res = await cancellations.razorpay_refund_webhook(_webhook_request("refund.processed"), "sig", conn)

    assert res["status"] == "duplicate"
    conn.execute.assert_not_awaited()
    webhook_env.assert_not_awaited()


@pytest.mark.asyncio
async def test_late_failed_webhook_does_not_undo_a_refund(webhook_env):
    conn = AsyncMock()
    conn.fetchrow.return_value = _refund_row(status="PROCESSED")

    res = await cancellations.razorpay_refund_webhook(_webhook_request("refund.failed"), "sig", conn)

    assert res["status"] == "duplicate"
    conn.execute.assert_not_awaited()
