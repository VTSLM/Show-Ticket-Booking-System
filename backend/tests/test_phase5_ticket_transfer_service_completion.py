"""Bulk coverage tests for remaining ticket-transfer service branches."""

from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import ticket_transfer as svc

USER = "11111111-1111-1111-1111-111111111111"
RECIPIENT = "22222222-2222-2222-2222-222222222222"
BOOKING = "33333333-3333-3333-3333-333333333333"
TRANSFER = "44444444-4444-4444-4444-444444444444"
PARENT = "55555555-5555-5555-5555-555555555555"
SEAT1 = "66666666-6666-6666-6666-666666666666"
SEAT2 = "77777777-7777-7777-7777-777777777777"


class Txn:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def conn_with_txn():
    conn = MagicMock()
    conn.transaction.return_value = Txn()
    return conn


# ---------------------------------------------------------------------------
# Small helpers / booking view
# ---------------------------------------------------------------------------


def test_transfer_block_reason_all_paths():
    future = datetime.now(timezone.utc) + timedelta(hours=2)
    base = {"status": "confirmed", "ticket_status": "available", "ticket_used": False, "start_time": future}
    assert svc._transfer_block_reason({**base, "status": "pending"}) == "Only confirmed bookings can be transferred"
    assert svc._transfer_block_reason({**base, "ticket_status": "cancelled"}) == "This ticket has been cancelled"
    assert (
        svc._transfer_block_reason({**base, "ticket_used": True})
        == "This booking has already been scanned at the venue"
    )
    assert (
        svc._transfer_block_reason({**base, "ticket_status": "used"})
        == "This booking has already been scanned at the venue"
    )
    assert (
        svc._transfer_block_reason({**base, "start_time": datetime.now(timezone.utc) - timedelta(minutes=1)})
        == "This show has already started"
    )
    assert svc._transfer_block_reason(base) is None


@pytest.mark.asyncio
async def test_booking_transfer_view_rejects_invalid_or_foreign_booking():
    conn = MagicMock()
    with pytest.raises(svc.TransferError, match="Booking not found"):
        await svc.booking_transfer_view(conn, USER, "not-a-uuid")

    conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(svc.TransferError, match="Booking not found"):
        await svc.booking_transfer_view(conn, USER, BOOKING)

    conn.fetchrow = AsyncMock(return_value={"user_id": "someone-else"})
    with pytest.raises(svc.TransferError, match="Booking not found"):
        await svc.booking_transfer_view(conn, USER, BOOKING)


@pytest.mark.asyncio
async def test_booking_transfer_view_covers_seat_transfer_and_all_sent_reason(monkeypatch):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": USER,
            "status": "confirmed",
            "ticket_status": "available",
            "ticket_used": False,
            "start_time": datetime.now(timezone.utc) + timedelta(hours=2),
            "event_title": "Hamlet",
        }
    )
    conn.fetch = AsyncMock(
        side_effect=[
            [
                {
                    "booking_seat_id": SEAT1,
                    "row_label": "A",
                    "seat_number": 1,
                    "seat_type": "standard",
                    "unit_price": 100,
                    "transfer_id": TRANSFER,
                    "transfer_status": "accepted",
                }
            ],
            [
                {
                    "id": TRANSFER,
                    "status": "accepted",
                    "recipient_name": None,
                    "recipient_contact": "r@example.com",
                    "requested_share_paise": None,
                    "demo_amount": None,
                    "demo_refund_status": None,
                    "is_used": False,
                    "created_at": None,
                    "responded_at": None,
                }
            ],
        ]
    )
    monkeypatch.setattr(svc, "_expire_for_booking", AsyncMock())
    monkeypatch.setattr(svc, "_seats_by_transfer", AsyncMock(return_value={TRANSFER: ["A1"]}))
    monkeypatch.setattr(svc, "available_zone_quantities", AsyncMock(return_value=[]))

    result = await svc.booking_transfer_view(conn, USER, BOOKING)
    assert result["can_transfer"] is False
    assert result["reason"] == "All seats on this booking have been sent to friends"
    assert result["seats"][0]["state"] == "transferred"
    assert result["transfers"][0]["recipient_name"] == "r@example.com"


@pytest.mark.asyncio
async def test_list_sent_formats_rows_and_calls_expiry_and_seat_lookup(monkeypatch):
    conn = MagicMock()
    row = {
        "id": TRANSFER,
        "status": "pending",
        "is_used": False,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "booking_id": BOOKING,
        "parent_transfer_id": PARENT,
        "recipient_contact": "r@example.com",
        "recipient_name": None,
        "event_title": "Hamlet",
        "start_time": datetime(2026, 2, 1, tzinfo=timezone.utc),
        "venue_name": "Hall",
        "city": "Gandhinagar",
    }
    conn.fetch = AsyncMock(return_value=[row])
    expire = AsyncMock()
    seats = AsyncMock(return_value={TRANSFER: ["A1"]})
    monkeypatch.setattr(svc, "_expire_for_user", expire)
    monkeypatch.setattr(svc, "_seats_by_transfer", seats)

    result = await svc.list_sent(conn, USER)
    expire.assert_awaited_once_with(conn, USER)
    seats.assert_awaited_once_with(conn, [TRANSFER])
    assert result[0]["is_forward"] is True
    assert result[0]["recipient_name"] == "r@example.com"
    assert result[0]["seats"] == ["A1"]


@pytest.mark.asyncio
async def test_list_available_formats_rows(monkeypatch):
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "booking_id": BOOKING,
                "event_title": "Hamlet",
                "poster_url": "poster",
                "start_time": datetime(2026, 2, 1, tzinfo=timezone.utc),
                "venue_name": "Hall",
                "city": "Gandhinagar",
                "seats": ["A1", "A2"],
                "pending_count": 2,
            }
        ]
    )
    result = await svc.list_available(conn, USER)
    assert result == [
        {
            "booking_id": BOOKING,
            "event_title": "Hamlet",
            "poster_url": "poster",
            "start_time": "2026-02-01T00:00:00+00:00",
            "venue_name": "Hall",
            "city": "Gandhinagar",
            "seats": ["A1", "A2"],
            "pending_count": 2,
        }
    ]


# ---------------------------------------------------------------------------
# Forwarding
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "parent_id,seat_ids,match",
    [
        ("bad", [SEAT1], "Transfer not found"),
        (PARENT, [], "Choose at least one"),
        (PARENT, ["bad-seat"], "Invalid seat"),
    ],
)
async def test_forward_transfer_rejects_basic_invalid_requests(parent_id, seat_ids, match):
    with pytest.raises(svc.TransferError, match=match):
        await svc.forward_transfer(MagicMock(), {"id": USER}, parent_id, seat_ids, "r@example.com")


@pytest.mark.asyncio
async def test_forward_transfer_rejects_blocked_booking(monkeypatch):
    conn = conn_with_txn()
    parent = {"to_user_id": USER, "status": "accepted", "is_used": False, "booking_id": BOOKING}
    monkeypatch.setattr(svc, "_load_for_update", AsyncMock(return_value=parent))
    conn.fetchrow = AsyncMock(
        return_value={
            "status": "confirmed",
            "ticket_status": "used",
            "ticket_used": False,
            "start_time": datetime.now(timezone.utc) + timedelta(hours=2),
        }
    )
    with pytest.raises(svc.TransferError, match="already been scanned"):
        await svc.forward_transfer(conn, {"id": USER}, PARENT, [SEAT1], "r@example.com")


@pytest.mark.asyncio
async def test_forward_transfer_reraises_non_404_or_non_email_recipient_error(monkeypatch):
    conn = conn_with_txn()
    monkeypatch.setattr(
        svc,
        "_load_for_update",
        AsyncMock(
            return_value={
                "to_user_id": USER,
                "status": "accepted",
                "is_used": False,
                "booking_id": BOOKING,
            }
        ),
    )
    conn.fetchrow = AsyncMock(
        return_value={
            "status": "confirmed",
            "ticket_status": "available",
            "ticket_used": False,
            "start_time": datetime.now(timezone.utc) + timedelta(hours=2),
            "event_title": "Hamlet",
            "venue_name": "Hall",
            "city": "Gandhinagar",
        }
    )
    monkeypatch.setattr(svc, "_expire_for_booking", AsyncMock())
    monkeypatch.setattr(svc, "find_recipient", AsyncMock(side_effect=svc.TransferError(409, "duplicate phone")))
    with pytest.raises(svc.TransferError, match="duplicate phone"):
        await svc.forward_transfer(conn, {"id": USER}, PARENT, [SEAT1], "9876543210")


@pytest.mark.asyncio
async def test_forward_transfer_invites_unknown_email(monkeypatch):
    conn = conn_with_txn()
    monkeypatch.setattr(
        svc,
        "_load_for_update",
        AsyncMock(
            return_value={
                "to_user_id": USER,
                "status": "accepted",
                "is_used": False,
                "booking_id": BOOKING,
            }
        ),
    )
    conn.fetchrow = AsyncMock(
        return_value={
            "status": "confirmed",
            "ticket_status": "available",
            "ticket_used": False,
            "start_time": datetime.now(timezone.utc) + timedelta(hours=2),
            "event_title": "Hamlet",
            "venue_name": "Hall",
            "city": "Gandhinagar",
        }
    )
    monkeypatch.setattr(svc, "find_recipient", AsyncMock(side_effect=svc.TransferError(404, "not found")))
    monkeypatch.setattr(svc, "_expire_for_booking", AsyncMock())
    conn.fetch = AsyncMock(return_value=[{"booking_seat_id": SEAT1, "row_label": "A", "seat_number": 1}])
    conn.fetchval = AsyncMock(return_value=TRANSFER)
    conn.execute = AsyncMock()

    result = await svc.forward_transfer(conn, {"id": USER, "name": "Asha"}, PARENT, [SEAT1], "r@example.com")
    assert result["invited"] is True
    assert result["recipient_name"] == "r@example.com"
    assert result["seats"] == ["A1"]


@pytest.mark.asyncio
async def test_forward_transfer_rejects_self_and_already_forwarded_seat(monkeypatch):
    conn = conn_with_txn()
    monkeypatch.setattr(
        svc,
        "_load_for_update",
        AsyncMock(
            return_value={
                "to_user_id": USER,
                "status": "accepted",
                "is_used": False,
                "booking_id": BOOKING,
            }
        ),
    )
    conn.fetchrow = AsyncMock(
        return_value={
            "status": "confirmed",
            "ticket_status": "available",
            "ticket_used": False,
            "start_time": datetime.now(timezone.utc) + timedelta(hours=2),
            "event_title": "Hamlet",
            "venue_name": "Hall",
            "city": "Gandhinagar",
        }
    )
    monkeypatch.setattr(
        svc, "find_recipient", AsyncMock(return_value={"id": USER, "name": "Asha", "email": "asha@example.com"})
    )
    with pytest.raises(svc.TransferError, match="yourself"):
        await svc.forward_transfer(conn, {"id": USER}, PARENT, [SEAT1], "asha@example.com")

    monkeypatch.setattr(
        svc, "find_recipient", AsyncMock(return_value={"id": RECIPIENT, "name": "Ravi", "email": "ravi@example.com"})
    )
    monkeypatch.setattr(svc, "_expire_for_booking", AsyncMock())
    conn.fetch = AsyncMock(return_value=[])
    with pytest.raises(svc.TransferError, match="aren't yours"):
        await svc.forward_transfer(conn, {"id": USER}, PARENT, [SEAT1], "ravi@example.com")


# ---------------------------------------------------------------------------
# QR entry and ticket data
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_empty_token():
    with pytest.raises(svc.TransferError, match="Invalid ticket QR code"):
        await svc.scan_transfer_qr(MagicMock(), {"id": USER}, "")


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_missing_or_non_owner():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(svc.TransferError, match="Ticket not found"):
        await svc.scan_transfer_qr(conn, {"id": USER, "roles": []}, "token")

    conn.fetchrow = AsyncMock(return_value={"is_owner": False})
    with pytest.raises(svc.TransferError, match="Ticket not found"):
        await svc.scan_transfer_qr(conn, {"id": USER, "roles": []}, "token")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "row,match,status",
    [
        (
            {"is_owner": True, "booking_status": "cancelled", "ticket_status": "available", "is_used": False},
            "cancelled",
            400,
        ),
        (
            {"is_owner": True, "booking_status": "confirmed", "ticket_status": "cancelled", "is_used": False},
            "cancelled",
            400,
        ),
        (
            {"is_owner": True, "booking_status": "confirmed", "ticket_status": "available", "is_used": True},
            "already been scanned",
            409,
        ),
    ],
)
async def test_scan_transfer_qr_rejects_cancelled_or_used(row, match, status):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=row)
    with pytest.raises(svc.TransferError) as exc:
        await svc.scan_transfer_qr(conn, {"id": USER, "roles": []}, "token")
    assert exc.value.status_code == status
    assert match in exc.value.detail


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_forwarded_or_concurrently_consumed_ticket(monkeypatch):
    base = {
        "id": TRANSFER,
        "booking_id": BOOKING,
        "is_owner": True,
        "booking_status": "confirmed",
        "ticket_status": "available",
        "is_used": False,
    }
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=base)
    monkeypatch.setattr(svc, "_seats_by_transfer", AsyncMock(return_value={}))
    with pytest.raises(svc.TransferError, match="forwarded"):
        await svc.scan_transfer_qr(conn, {"id": USER, "roles": []}, "token")

    monkeypatch.setattr(svc, "_seats_by_transfer", AsyncMock(return_value={TRANSFER: ["A1"]}))
    conn.fetchval = AsyncMock(return_value=None)
    with pytest.raises(svc.TransferError, match="already scanned"):
        await svc.scan_transfer_qr(conn, {"id": USER, "roles": []}, "token")


@pytest.mark.asyncio
async def test_scan_transfer_qr_success(monkeypatch):
    row = {
        "id": TRANSFER,
        "booking_id": BOOKING,
        "is_owner": False,
        "booking_status": "confirmed",
        "ticket_status": "available",
        "is_used": False,
        "event_title": "Hamlet",
        "start_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "venue_name": "Hall",
        "screen_name": "Screen 1",
        "user_name": "Ravi",
        "user_email": "ravi@example.com",
    }
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=row)
    conn.fetchval = AsyncMock(return_value=TRANSFER)
    monkeypatch.setattr(svc, "_seats_by_transfer", AsyncMock(return_value={TRANSFER: ["A1"]}))
    result = await svc.scan_transfer_qr(conn, {"id": USER, "roles": ["admin"]}, "token")
    assert result["success"] is True
    assert result["seats"] == ["A1"]
    assert result["attendee"]["email"] == "ravi@example.com"


@pytest.mark.asyncio
async def test_seats_left_and_close_and_has_accepted(monkeypatch):
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {"row_label": "A", "seat_number": 1, "transferred": False},
            {"row_label": "B", "seat_number": 2, "transferred": True},
        ]
    )
    assert await svc.seats_left_on_booking(conn, BOOKING) == (2, ["A1"])

    monkeypatch.setattr(svc, "_expire_for_booking", AsyncMock())
    conn.execute = AsyncMock()
    await svc.close_pending_for_booking(conn, BOOKING)
    conn.execute.assert_awaited_once()

    conn.fetchval = AsyncMock(return_value=True)
    assert await svc.has_accepted_transfers(conn, BOOKING) is True


@pytest.mark.asyncio
async def test_received_ticket_data_rejects_invalid_missing_cancelled_and_forwarded(monkeypatch):
    conn = MagicMock()
    with pytest.raises(svc.TransferError, match="Ticket not found"):
        await svc.received_ticket_data(conn, USER, "bad")

    conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(svc.TransferError, match="Ticket not found"):
        await svc.received_ticket_data(conn, USER, TRANSFER)

    conn.fetchrow = AsyncMock(
        return_value={
            "to_user_id": RECIPIENT,
            "status": "accepted",
            "booking_status": "cancelled",
            "ticket_status": "available",
        }
    )
    with pytest.raises(svc.TransferError, match="booking was cancelled"):
        await svc.received_ticket_data(conn, RECIPIENT, TRANSFER)

    conn.fetchrow = AsyncMock(
        return_value={
            "to_user_id": RECIPIENT,
            "status": "accepted",
            "booking_status": "confirmed",
            "ticket_status": "available",
        }
    )
    conn.fetch = AsyncMock(side_effect=[[], []])
    with pytest.raises(svc.TransferError, match="forwarded"):
        await svc.received_ticket_data(conn, RECIPIENT, TRANSFER)


@pytest.mark.asyncio
async def test_received_ticket_data_returns_seats_and_zones():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": TRANSFER,
            "to_user_id": RECIPIENT,
            "status": "accepted",
            "booking_status": "confirmed",
            "ticket_status": "available",
            "qr_token": "qr",
            "booking_id": BOOKING,
            "event_title": "Hamlet",
            "start_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "venue_name": "Hall",
            "city": "Gandhinagar",
            "screen_name": "Screen 1",
            "user_name": "Ravi",
            "user_email": "ravi@example.com",
            "sender_name": "Asha",
        }
    )
    conn.fetch = AsyncMock(
        side_effect=[
            [{"row_label": "A", "seat_number": 1, "seat_type": "standard", "price": 100}],
            [{"name": "Gold", "quantity": 2, "unit_price": 150}],
        ]
    )
    result = await svc.received_ticket_data(conn, RECIPIENT, TRANSFER)
    assert result["booking_id"] == TRANSFER
    assert len(result["seats"]) == 2
    assert result["seats"][1]["row_label"] == "Gold"
    assert result["total_amount"] == 400.0
