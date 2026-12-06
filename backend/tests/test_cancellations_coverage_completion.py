import json
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException

from routers import cancellations


BOOKING_ID = "11111111-2222-3333-4444-555555555555"
SHOW_ID = "22222222-3333-4444-5555-666666666666"
USER_ID = "270baccb-3b2a-45ae-a3ad-75aa64426d66"
OTHER_USER_ID = "99999999-9999-9999-9999-999999999999"
PAYMENT_ID = "44444444-4444-4444-4444-444444444444"

CURRENT_USER = {"id": USER_ID, "email": "customer@example.com", "role": "customer"}
ADMIN_USER = {"id": "admin-id-123", "email": "admin@ticketflow.com", "role": "admin"}

POLICY = {
    "name": "Standard",
    "cutoff_hours": 2,
    "deduction_percentage": 0.0,
    "flat_cancellation_fee": 0.0,
    "is_refundable": True,
    "description": "Standard policy",
}


def booking_row(**overrides):
    row = {
        "id": BOOKING_ID,
        "user_id": USER_ID,
        "show_id": SHOW_ID,
        "status": "confirmed",
        "total_amount": Decimal("1000.00"),
        "paid_amount": Decimal("1000.00"),
        "start_time": datetime.now(timezone.utc) + timedelta(days=2),
        "event_title": "Test Event",
        "poster_url": None,
        "venue_name": "Test Venue",
        "venue_city": "Vadodara",
        "user_name": "Customer",
        "user_email": "customer@example.com",
        "payment_id": PAYMENT_ID,
        "payment_status": "successful",
        "transaction_id": "pay_rzp_123",
        "razorpay_refund_id": None,
        "refunded_amount": None,
        "refunded_at": None,
        "cancellation_policy_id": None,
        "cancellation_reason": None,
        "cancellation_notes": None,
        "cancellation_charge": None,
        "refund_amount": None,
        "refund_status": None,
        "cancelled_at": None,
    }
    row.update(overrides)
    return row


def make_conn():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchval = AsyncMock(return_value=0)
    conn.execute = AsyncMock()

    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=conn)
    tx.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=tx)
    return conn


# ---------------------------------------------------------------------------
# Helper query coverage
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def mock_accepted_transfers():
    with patch.object(
        cancellations,
        "has_accepted_transfers",
        new=AsyncMock(return_value=False),
    ):
        yield


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_not_found():
    conn = make_conn()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert exc.value.status_code == 404
    assert exc.value.detail == "Booking not found"


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_unauthorized():
    conn = make_conn()
    conn.fetchrow.return_value = booking_row(user_id=OTHER_USER_ID)

    with pytest.raises(HTTPException) as exc:
        await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert exc.value.status_code == 403
    assert "Unauthorized" in exc.value.detail


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_skips_optional_seat_and_zone_queries_when_unavailable():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=booking_row())
    # No fetch/fetchval attributes: exercises the hasattr/callable false paths.

    result = await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert result["seats_info"] == []
    assert result["zone_tickets"] == 0
    assert result["refund_info"] is None


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_handles_seat_fetch_failure():
    conn = make_conn()
    conn.fetchrow.return_value = booking_row()
    conn.fetch.side_effect = Exception("seat query failed")

    result = await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert result["seats_info"] == []
    assert result["zone_tickets"] == 0


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_handles_zone_fetch_failure():
    conn = make_conn()
    conn.fetchrow.return_value = booking_row()
    conn.fetch.return_value = []
    conn.fetchval.side_effect = Exception("zone query failed")

    result = await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert result["seats_info"] == []
    assert result["zone_tickets"] == 0


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_handles_nonawaitable_optional_queries():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=booking_row())
    conn.fetch = MagicMock(return_value=[])
    conn.fetchval = MagicMock(return_value=2)

    result = await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert result["seats_info"] == []
    assert result["zone_tickets"] == 0


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_converts_optional_rows_and_zone_count():
    conn = make_conn()
    conn.fetchrow.return_value = booking_row()
    conn.fetch.return_value = [
        {
            "id": "ss1",
            "row_label": "A",
            "seat_number": 1,
            "seat_type": "standard",
            "price": Decimal("500"),
        },
        {
            "id": "ss2",
            "row_label": "A",
            "seat_number": 2,
            "seat_type": "premium",
            "price": Decimal("500"),
        },
    ]
    conn.fetchval.return_value = 3

    result = await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn)

    assert len(result["seats_info"]) == 2
    assert result["seats_info"][0]["row_label"] == "A"
    assert result["zone_tickets"] == 3
    assert result["refund_info"] is None


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_without_user_scope():
    conn = make_conn()
    row = booking_row(user_id=OTHER_USER_ID)
    conn.fetchrow.return_value = row

    result = await cancellations._fetch_booking_for_cancellation(BOOKING_ID, None, conn)

    assert result["user_id"] == OTHER_USER_ID


@pytest.mark.asyncio
async def test_fetch_booking_for_cancellation_for_update_adds_lock():
    conn = make_conn()
    conn.fetchrow.return_value = booking_row()

    await cancellations._fetch_booking_for_cancellation(BOOKING_ID, USER_ID, conn, for_update=True)

    sql = conn.fetchrow.await_args.args[0]
    assert "FOR UPDATE OF b" in sql


# ---------------------------------------------------------------------------
# Eligibility endpoint coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_check_cancel_eligibility_returns_full_payload():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetch.return_value = [
        {"row_label": "A", "seat_number": 1},
        {"row_label": "B", "seat_number": 2},
    ]
    conn.fetchval.return_value = 2

    with patch.object(
        cancellations,
        "evaluate_cancellation_eligibility",
        return_value=(
            True,
            "",
            {
                "expected_refund": 900.0,
                "cancellation_charge": 100.0,
                "has_payment": True,
            },
        ),
    ):
        result = await cancellations.check_cancel_eligibility(BOOKING_ID, CURRENT_USER, conn)

    assert result["eligible"] is True
    assert result["cancellable"] is True
    assert result["event_title"] == "Test Event"
    assert result["venue_name"] == "Test Venue"
    assert result["venue_city"] == "Vadodara"
    assert result["seats"] == ["A1", "B2"]
    assert result["total_seats"] == 4
    assert result["total_paid"] == 1000.0
    assert result["breakdown"]["expected_refund"] == 900.0


@pytest.mark.asyncio
async def test_check_cancel_eligibility_ineligible_policy():
    conn = make_conn()
    conn.fetchrow.side_effect = [booking_row(), POLICY]

    with patch.object(
        cancellations,
        "evaluate_cancellation_eligibility",
        return_value=(False, "Cancellation deadline has passed.", {}),
    ):
        result = await cancellations.check_cancel_eligibility(BOOKING_ID, CURRENT_USER, conn)

    assert result["eligible"] is False
    assert result["cancellable"] is False
    assert result["reason"] == "Cancellation deadline has passed."
    assert result["breakdown"] == {}


@pytest.mark.asyncio
async def test_check_cancel_eligibility_handles_missing_start_time():
    conn = make_conn()
    conn.fetchrow.side_effect = [
        booking_row(start_time=None),
        POLICY,
    ]

    with patch.object(
        cancellations,
        "evaluate_cancellation_eligibility",
        return_value=(False, "Show timing information is unavailable.", {}),
    ):
        result = await cancellations.check_cancel_eligibility(BOOKING_ID, CURRENT_USER, conn)

    assert result["start_time"] is None
    assert result["seats"] == []


# ---------------------------------------------------------------------------
# Cancellation transaction + refund branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cancel_without_request_uses_default_reason_and_no_comments():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {
                    "expected_refund": 900.0,
                    "cancellation_charge": 100.0,
                    "has_payment": True,
                },
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(return_value="rfnd_success"),
        ),
        patch.object(
            cancellations,
            "create_notification",
            new=AsyncMock(),
        ),
        patch.object(
            cancellations,
            "notify_admins",
            new=AsyncMock(),
        ),
        patch.object(
            cancellations,
            "send_cancellation_email",
            new=AsyncMock(),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["status"] == "cancelled"
    assert result["refund_status"] == "refunded"
    assert result["refund_amount"] == 900.0
    assert result["cancellation_charge"] == 100.0
    assert result["razorpay_refund_id"] == "rfnd_success"

    booking_update = next(c for c in conn.execute.await_args_list if "UPDATE bookings" in c.args[0])
    assert booking_update.args[1] == "Change of plans"
    assert booking_update.args[2] is None


@pytest.mark.asyncio
async def test_cancel_rejects_ineligible_policy():
    conn = make_conn()
    conn.fetchrow.side_effect = [booking_row(), POLICY]

    with patch.object(
        cancellations,
        "evaluate_cancellation_eligibility",
        return_value=(False, "Already cancelled.", {}),
    ):
        with pytest.raises(HTTPException) as exc:
            await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert exc.value.status_code == 400
    assert exc.value.detail == "Already cancelled."


@pytest.mark.asyncio
async def test_cancel_rejects_accepted_transfers():
    conn = make_conn()
    conn.fetchrow.side_effect = [booking_row(), POLICY]

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 900.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "has_accepted_transfers",
            new=AsyncMock(return_value=True),
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert exc.value.status_code == 400
    assert "transferred" in exc.value.detail
    assert not any("UPDATE bookings" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_cancel_unpaid_booking_no_refund_record_or_gateway():
    conn = make_conn()
    row = booking_row(
        payment_id=None,
        transaction_id=None,
        paid_amount=None,
    )
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = None

    gateway = AsyncMock()

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {
                    "expected_refund": 0.0,
                    "cancellation_charge": 0.0,
                    "has_payment": False,
                },
            ),
        ),
        patch.object(cancellations, "initiate_razorpay_refund", new=gateway),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_initiated"] is False
    assert result["refund_status"] == "not_applicable"
    assert result["refund_amount"] == 0.0
    assert gateway.await_count == 0


@pytest.mark.asyncio
async def test_cancel_refund_record_insert_failure_is_swallowed():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.side_effect = Exception("refund insert failed")

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 1000.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(return_value="rfnd_insert_failure"),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "refunded"


@pytest.mark.asyncio
async def test_cancel_background_task_path_marks_processed_and_schedules_refund():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    tasks = BackgroundTasks()
    refund_and_record = AsyncMock()

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 900.0, "cancellation_charge": 100.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "refund_and_record",
            new=refund_and_record,
        ),
        patch.object(
            cancellations,
            "create_notification",
            new=AsyncMock(),
        ),
        patch.object(
            cancellations,
            "send_cancellation_email",
            new=AsyncMock(),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, tasks, CURRENT_USER, conn, None)

    # the refund runs in the background; the webhook marks it refunded later
    assert result["refund_status"] == "pending"
    assert result["refund_initiated"] is True
    assert len(tasks.tasks) == 1

    await tasks()
    refund_and_record.assert_awaited_once_with(
        str(PAYMENT_ID),
        "pay_rzp_123",
        90000,
        "refund-db-1",
        BOOKING_ID,
    )


@pytest.mark.asyncio
async def test_cancel_gateway_returns_string_success():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(return_value="rfnd_string"),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "refunded"
    assert result["razorpay_refund_id"] == "rfnd_string"


@pytest.mark.asyncio
async def test_cancel_gateway_dict_processed_updates_refund_payment_and_booking():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(
                return_value={
                    "id": "rfnd_processed",
                    "status": "processed",
                }
            ),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "refunded"
    assert result["razorpay_refund_id"] == "rfnd_processed"
    sql = [c.args[0] for c in conn.execute.await_args_list]
    assert any("SET razorpay_refund_id" in s for s in sql)
    assert any("SET refund_status = 'REFUNDED'" in s for s in sql)


@pytest.mark.asyncio
async def test_cancel_gateway_dict_failed_notifies_admins():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"
    notify_admins = AsyncMock()

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(return_value={"id": "rfnd_failed", "status": "failed", "error": "Declined"}),
        ),
        patch.object(
            cancellations,
            "notify_admins",
            new=notify_admins,
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "failed"
    assert result["message"].startswith("Booking cancelled. Automatic gateway refund failed")
    notify_admins.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_gateway_dict_pending_updates_pending_status():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(return_value={"id": "rfnd_pending", "status": "pending"}),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "pending"
    assert result["razorpay_refund_id"] == "rfnd_pending"


@pytest.mark.asyncio
async def test_cancel_gateway_exception_marks_failed_and_alerts_admins():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"
    notify_admins = AsyncMock()

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(side_effect=RuntimeError("Gateway down")),
        ),
        patch.object(
            cancellations,
            "notify_admins",
            new=notify_admins,
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "failed"
    assert result["razorpay_refund_id"] is None
    notify_admins.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_notification_branches_success_and_email():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    create_notification = AsyncMock()
    send_email = AsyncMock()

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(return_value="rfnd_notify"),
        ),
        patch.object(
            cancellations,
            "create_notification",
            new=create_notification,
        ),
        patch.object(
            cancellations,
            "send_cancellation_email",
            new=send_email,
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["refund_status"] == "refunded"
    assert create_notification.await_count == 2
    send_email.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_notification_exception_is_swallowed():
    conn = make_conn()
    row = booking_row(user_email="customer@example.com")
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 0.0, "cancellation_charge": 0.0, "has_payment": False},
            ),
        ),
        patch.object(
            cancellations,
            "create_notification",
            new=AsyncMock(side_effect=RuntimeError("notification failed")),
        ),
        patch.object(
            cancellations,
            "send_cancellation_email",
            new=AsyncMock(side_effect=RuntimeError("email failed")),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["status"] == "cancelled"


@pytest.mark.asyncio
async def test_cancel_without_user_id_skips_user_notification():
    conn = make_conn()
    row = booking_row(user_email=None)
    conn.fetchrow.side_effect = [row, POLICY]

    create_notification = AsyncMock()

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 0.0, "cancellation_charge": 0.0, "has_payment": False},
            ),
        ),
        patch.object(
            cancellations,
            "create_notification",
            new=create_notification,
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, {}, conn, None)

    assert result["refund_initiated"] is False
    create_notification.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancel_message_for_failed_refund():
    conn = make_conn()
    row = booking_row()
    conn.fetchrow.side_effect = [row, POLICY]
    conn.fetchval.return_value = "refund-db-1"

    with (
        patch.object(
            cancellations,
            "evaluate_cancellation_eligibility",
            return_value=(
                True,
                "",
                {"expected_refund": 500.0, "cancellation_charge": 0.0, "has_payment": True},
            ),
        ),
        patch.object(
            cancellations,
            "initiate_razorpay_refund",
            new=AsyncMock(side_effect=RuntimeError("Gateway down")),
        ),
        patch.object(
            cancellations,
            "notify_admins",
            new=AsyncMock(),
        ),
    ):
        result = await cancellations.cancel_booking(BOOKING_ID, None, CURRENT_USER, conn, None)

    assert result["message"].startswith("Booking cancelled. Automatic gateway refund failed")


# ---------------------------------------------------------------------------
# Refund status endpoint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_refund_status_with_refund_record():
    conn = make_conn()
    row = booking_row(
        refund_status=None,
        refund_amount=Decimal("700"),
        cancellation_charge=Decimal("50"),
        cancelled_at=datetime.now(timezone.utc),
    )
    conn.fetchrow.side_effect = [
        row,
        {
            "id": "refund-1",
            "amount": Decimal("700"),
            "cancellation_charge": Decimal("50"),
            "status": "PROCESSED",
            "razorpay_payment_id": "pay_rzp",
            "razorpay_refund_id": "rfnd_1",
            "failure_reason": None,
            "retry_count": 0,
            "last_retried_at": None,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
            "completed_at": datetime.now(timezone.utc),
        },
    ]

    result = await cancellations.get_booking_refund_status(BOOKING_ID, CURRENT_USER, conn)

    assert result["booking_status"] == "confirmed"
    assert result["refund_status"] == "refunded"
    assert result["total_amount"] == 1000.0
    assert result["refund_amount"] == 700.0
    assert result["refund"]["id"] == "refund-1"


@pytest.mark.asyncio
async def test_refund_status_uses_booking_status_when_refund_status_exists():
    conn = make_conn()
    row = booking_row(
        refund_status="REFUNDED",
        refund_amount=Decimal("900"),
        cancellation_charge=Decimal("100"),
        cancelled_at=None,
    )
    conn.fetchrow.side_effect = [row, None]

    result = await cancellations.get_booking_refund_status(BOOKING_ID, CURRENT_USER, conn)

    assert result["refund_status"] == "refunded"
    assert result["refund"] is None


@pytest.mark.asyncio
async def test_refund_status_handles_refund_query_exception():
    conn = make_conn()
    conn.fetchrow.side_effect = [
        booking_row(refund_amount=0, cancellation_charge=0),
        Exception("refund query failed"),
    ]

    result = await cancellations.get_booking_refund_status(BOOKING_ID, CURRENT_USER, conn)

    assert result["refund"] is None
    assert result["refund_status"] == "not_applicable"


# ---------------------------------------------------------------------------
# Webhook coverage
# ---------------------------------------------------------------------------


def make_request(payload):
    request = Mock()
    request.body = AsyncMock(return_value=json.dumps(payload).encode("utf-8"))
    return request


@pytest.mark.asyncio
async def test_webhook_secret_missing():
    conn = make_conn()
    request = make_request({})

    with patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", ""):
        with pytest.raises(HTTPException) as exc:
            await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert exc.value.status_code == 500


@pytest.mark.asyncio
async def test_webhook_missing_signature():
    conn = make_conn()
    request = make_request({})

    with patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"):
        with pytest.raises(HTTPException) as exc:
            await cancellations.razorpay_refund_webhook(request, None, conn)

    assert exc.value.status_code == 400
    assert "Invalid webhook signature" in exc.value.detail


@pytest.mark.asyncio
async def test_webhook_invalid_signature():
    conn = make_conn()
    request = make_request({})

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=False,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await cancellations.razorpay_refund_webhook(request, "bad", conn)

    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_webhook_invalid_json():
    conn = make_conn()
    request = Mock()
    request.body = AsyncMock(return_value=b"{not-json")

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert exc.value.status_code == 400
    assert exc.value.detail == "Invalid JSON payload"


@pytest.mark.asyncio
async def test_webhook_no_refund_entity():
    conn = make_conn()
    request = make_request(
        {
            "event": "refund.processed",
            "payload": {"refund": {"entity": {}}},
        }
    )

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
    ):
        result = await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert result == {"status": "ignored", "reason": "No refund entity found"}


@pytest.mark.asyncio
async def test_webhook_demo_transfer_refund_is_ignored():
    conn = make_conn()
    request = make_request(
        {
            "event": "refund.processed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rfnd_demo",
                        "payment_id": "pay_demo",
                        "receipt": f"tr_{BOOKING_ID}",
                        "notes": {"ticketflow_demo_transfer_id": BOOKING_ID},
                    }
                }
            },
        }
    )

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
    ):
        result = await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert result["reason"] == "Transfer demo refund"
    conn.fetchrow.assert_not_awaited()


@pytest.mark.asyncio
async def test_webhook_refund_not_mapped():
    conn = make_conn()
    conn.fetchrow.return_value = None

    request = make_request(
        {
            "event": "refund.processed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rfnd_unknown",
                        "payment_id": "pay_unknown",
                    }
                }
            },
        }
    )

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
    ):
        result = await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert result["reason"] == "Refund record not mapped"


@pytest.mark.asyncio
async def test_webhook_refund_processed():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "id": "refund-1",
        "booking_id": BOOKING_ID,
        "user_id": USER_ID,
        "amount": Decimal("900"),
        "event_title": "Concert",
        "user_email": "user@example.com",
        "user_name": "Customer",
    }

    create_notification = AsyncMock()
    email = AsyncMock()

    request = make_request(
        {
            "event": "refund.processed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rfnd_processed",
                        "payment_id": "pay_rzp",
                    }
                }
            },
        }
    )

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
        patch.object(cancellations, "create_notification", new=create_notification),
        patch.object(cancellations, "send_refund_status_email", new=email),
    ):
        result = await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert result == {"status": "success", "event": "refund.processed"}
    create_notification.assert_awaited_once()
    email.assert_awaited_once()


@pytest.mark.asyncio
async def test_webhook_refund_failed():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "id": "refund-1",
        "booking_id": BOOKING_ID,
        "user_id": USER_ID,
        "amount": Decimal("900"),
        "event_title": "Concert",
        "user_email": "",
        "user_name": "Customer",
    }

    create_notification = AsyncMock()
    notify_admins = AsyncMock()
    email = AsyncMock()

    request = make_request(
        {
            "event": "refund.failed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rfnd_failed",
                        "payment_id": "pay_rzp",
                        "error_description": "Bank rejected refund",
                    }
                }
            },
        }
    )

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
        patch.object(cancellations, "create_notification", new=create_notification),
        patch.object(cancellations, "notify_admins", new=notify_admins),
        patch.object(cancellations, "send_refund_status_email", new=email),
    ):
        result = await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert result["event"] == "refund.failed"
    create_notification.assert_awaited_once()
    notify_admins.assert_awaited_once()
    email.assert_awaited_once()


@pytest.mark.asyncio
async def test_webhook_unknown_event_still_returns_success():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "id": "refund-1",
        "booking_id": BOOKING_ID,
        "user_id": USER_ID,
        "amount": Decimal("100"),
        "event_title": "Event",
        "user_email": "",
        "user_name": "",
    }

    request = make_request(
        {
            "event": "refund.created",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rfnd_created",
                        "payment_id": "pay_rzp",
                    }
                }
            },
        }
    )

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(
            cancellations,
            "verify_razorpay_webhook_signature",
            return_value=True,
        ),
    ):
        result = await cancellations.razorpay_refund_webhook(request, "sig", conn)

    assert result == {"status": "success", "event": "refund.created"}


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_list_without_filters():
    conn = make_conn()
    conn.fetch.return_value = [{"booking_id": BOOKING_ID, "refund_status": "PENDING"}]

    result = await cancellations.list_admin_cancellations(
        search=None,
        refund_status=None,
        current_admin=ADMIN_USER,
        conn=conn,
    )

    assert result == [
        {
            "booking_id": BOOKING_ID,
            "refund_status": "pending",
            "refund_status_label": "Refund pending",
            "detailed_refund_status": None,
        }
    ]
    assert conn.fetch.await_args.args[1:] == ()


@pytest.mark.asyncio
async def test_admin_list_with_refund_status_filter():
    conn = make_conn()
    conn.fetch.return_value = []

    await cancellations.list_admin_cancellations(
        search=None,
        refund_status="failed",
        current_admin=ADMIN_USER,
        conn=conn,
    )

    args = conn.fetch.await_args.args
    assert args[1] == ["FAILED", "REFUND_FAILED"]
    assert "UPPER(COALESCE(b.refund_status, 'NOT_APPLICABLE')) = ANY" in args[0]


@pytest.mark.asyncio
async def test_admin_list_with_search_filter():
    conn = make_conn()
    conn.fetch.return_value = []

    await cancellations.list_admin_cancellations(
        search="  Concert  ",
        refund_status="all",
        current_admin=ADMIN_USER,
        conn=conn,
    )

    args = conn.fetch.await_args.args
    assert args[1] == "%Concert%"
    assert "ILIKE" in args[0]


@pytest.mark.asyncio
async def test_admin_list_with_both_filters():
    conn = make_conn()
    conn.fetch.return_value = []

    await cancellations.list_admin_cancellations(
        search="Alice",
        refund_status="processed",
        current_admin=ADMIN_USER,
        conn=conn,
    )

    args = conn.fetch.await_args.args
    assert args[1:] == (["COMPLETED", "PROCESSED", "REFUNDED", "SUCCESSFUL"], "%Alice%")


@pytest.mark.asyncio
async def test_admin_retry_refund_not_found():
    conn = make_conn()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await cancellations.retry_failed_refund(
            "refund-1",
            cancellations.RetryRefundRequest(notes="retry"),
            ADMIN_USER,
            conn,
        )

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_admin_retry_refund_rejects_non_retryable_status():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "status": "PROCESSED",
        "amount": Decimal("500"),
        "razorpay_payment_id": "pay_rzp",
        "booking_id": BOOKING_ID,
    }

    with pytest.raises(HTTPException) as exc:
        await cancellations.retry_failed_refund(
            "refund-1",
            cancellations.RetryRefundRequest(),
            ADMIN_USER,
            conn,
        )

    assert exc.value.status_code == 400
    assert "cannot be retried" in exc.value.detail


@pytest.mark.asyncio
async def test_admin_retry_refund_success_string_response():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "status": "FAILED",
        "amount": Decimal("500"),
        "razorpay_payment_id": "pay_rzp",
        "booking_id": BOOKING_ID,
    }

    with patch.object(
        cancellations,
        "initiate_razorpay_refund",
        new=AsyncMock(return_value="rfnd_retry"),
    ):
        result = await cancellations.retry_failed_refund(
            "refund-1",
            cancellations.RetryRefundRequest(notes="retry"),
            ADMIN_USER,
            conn,
        )

    assert result["refund_status"] == "refunded"
    assert result["razorpay_refund_id"] == "rfnd_retry"


@pytest.mark.asyncio
async def test_admin_retry_refund_processing_dict_response():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "status": "PENDING",
        "amount": Decimal("500"),
        "razorpay_payment_id": "pay_rzp",
        "booking_id": BOOKING_ID,
    }

    with patch.object(
        cancellations,
        "initiate_razorpay_refund",
        new=AsyncMock(return_value={"id": "rfnd_processing", "status": "pending"}),
    ):
        result = await cancellations.retry_failed_refund(
            "refund-1",
            cancellations.RetryRefundRequest(),
            ADMIN_USER,
            conn,
        )

    assert result["refund_status"] == "pending"


@pytest.mark.asyncio
async def test_admin_retry_refund_failure_updates_record_and_raises_500():
    conn = make_conn()
    conn.fetchrow.return_value = {
        "status": "FAILED",
        "amount": Decimal("500"),
        "razorpay_payment_id": "pay_rzp",
        "booking_id": BOOKING_ID,
    }

    with patch.object(
        cancellations,
        "initiate_razorpay_refund",
        new=AsyncMock(side_effect=RuntimeError("gateway timeout")),
    ):
        with pytest.raises(HTTPException) as exc:
            await cancellations.retry_failed_refund(
                "refund-1",
                cancellations.RetryRefundRequest(notes="retry"),
                ADMIN_USER,
                conn,
            )

    assert exc.value.status_code == 500
    assert "could not be retried" in exc.value.detail
    assert any("SET status = 'FAILED'" in c.args[0] for c in conn.execute.await_args_list)
