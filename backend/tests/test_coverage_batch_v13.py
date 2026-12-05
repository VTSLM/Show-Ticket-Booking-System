from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services import ticket_transfer as svc


USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"
BOOKING_ID = "33333333-3333-3333-3333-333333333333"
TRANSFER_ID = "44444444-4444-4444-4444-444444444444"
CHILD_ID = "55555555-5555-5555-5555-555555555555"
SEAT_ID = "66666666-6666-6666-6666-666666666666"


def conn():
    c = MagicMock()
    c.fetch = AsyncMock(return_value=[])
    c.fetchrow = AsyncMock(return_value=None)
    c.fetchval = AsyncMock(return_value=None)
    c.execute = AsyncMock(return_value="UPDATE 1")
    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=c)
    tx.__aexit__ = AsyncMock(return_value=False)
    c.transaction = MagicMock(return_value=tx)
    return c


def booking(**overrides):
    row = {
        "id": BOOKING_ID,
        "user_id": USER_ID,
        "status": "confirmed",
        "start_time": datetime.now(timezone.utc) + timedelta(days=2),
        "event_title": "Test Event",
        "venue_name": "Test Venue",
        "city": "Vadodara",
        "screen_name": "Screen 1",
        "owner_name": "Owner",
        "owner_email": "owner@example.com",
        "ticket_status": "valid",
        "ticket_used": False,
    }
    row.update(overrides)
    return row


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def test_started_none_and_naive_datetime(monkeypatch):
    fixed_now = datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(svc, "_now", lambda: fixed_now)

    assert svc._started(None) is False
    future_naive = datetime(2026, 12, 3, 21, 0)
    assert svc._started(future_naive) is False
    past_naive = datetime(2026, 12, 3, 19, 0)
    assert svc._started(past_naive) is True


@pytest.mark.asyncio
async def test_notify_transfer_serializes_payload():
    c = conn()
    await svc._notify_transfer(c, USER_ID, "transfer.received", {"transfer_id": TRANSFER_ID})
    c.execute.assert_awaited_once()
    args = c.execute.await_args.args
    assert args[0].startswith("INSERT INTO notifications")
    assert args[1] == USER_ID
    assert args[2] == "transfer.received"
    assert '"transfer_id": "44444444-4444-4444-4444-444444444444"' in args[3]


@pytest.mark.asyncio
async def test_seats_by_transfer_includes_seats_and_zones():
    c = conn()
    c.fetch.side_effect = [
        [
            {
                "transfer_id": TRANSFER_ID,
                "row_label": "A",
                "seat_number": 1,
                "seat_type": "standard",
            }
        ],
        [
            {
                "transfer_id": TRANSFER_ID,
                "name": "VIP",
                "quantity": 2,
            }
        ],
    ]

    result = await svc._seats_by_transfer(c, [TRANSFER_ID], active_only=True)

    assert result == {TRANSFER_ID: ["A1", "VIP × 2"]}


@pytest.mark.asyncio
async def test_seats_by_transfer_empty_ids():
    c = conn()
    assert await svc._seats_by_transfer(c, []) == {}
    c.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_expire_pending_transfers_delegates_to_expirer():
    c = conn()
    with patch.object(svc, "_expire_transfers", new=AsyncMock()) as expire:
        await svc.expire_pending_transfers(c)
    expire.assert_awaited_once_with(c)


# ---------------------------------------------------------------------------
# Booking transfer view
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_booking_transfer_view_rejects_invalid_uuid():
    with pytest.raises(svc.TransferError) as exc:
        await svc.booking_transfer_view(conn(), USER_ID, "not-a-uuid")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_booking_transfer_view_rejects_missing_or_other_owner():
    c = conn()
    c.fetchrow.return_value = None
    with pytest.raises(svc.TransferError) as exc:
        await svc.booking_transfer_view(c, USER_ID, BOOKING_ID)
    assert exc.value.status_code == 404

    c.fetchrow.return_value = booking(user_id=OTHER_USER_ID)
    with pytest.raises(svc.TransferError) as exc:
        await svc.booking_transfer_view(c, USER_ID, BOOKING_ID)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_booking_transfer_view_all_seats_sent_sets_block_reason():
    c = conn()
    c.fetchrow.return_value = booking()
    c.fetch.side_effect = [
        [
            {
                "booking_seat_id": SEAT_ID,
                "row_label": "A",
                "seat_number": 1,
                "seat_type": "standard",
                "unit_price": Decimal("500"),
                "transfer_id": TRANSFER_ID,
                "transfer_status": "accepted",
            }
        ],
        [],
    ]

    with (
        patch.object(svc, "_expire_for_booking", new=AsyncMock()),
        patch.object(svc, "_seats_by_transfer", new=AsyncMock(return_value={})),
        patch.object(svc, "available_zone_quantities", new=AsyncMock(return_value=[])),
    ):
        result = await svc.booking_transfer_view(c, USER_ID, BOOKING_ID)

    assert result["can_transfer"] is False
    assert result["reason"] == "All seats on this booking have been sent to friends"
    assert result["seats"][0]["state"] == "transferred"


# ---------------------------------------------------------------------------
# Listing helpers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_sent_formats_forward_and_normal_transfers():
    c = conn()
    c.fetch.return_value = [
        {
            "id": TRANSFER_ID,
            "status": "pending",
            "is_used": False,
            "created_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
            "booking_id": BOOKING_ID,
            "parent_transfer_id": CHILD_ID,
            "recipient_contact": "9876543210",
            "recipient_name": None,
            "event_title": "Event",
            "start_time": datetime(2026, 2, 3, tzinfo=timezone.utc),
            "venue_name": "Venue",
            "city": "Ahmedabad",
        }
    ]

    with (
        patch.object(svc, "_expire_for_user", new=AsyncMock()),
        patch.object(svc, "_seats_by_transfer", new=AsyncMock(return_value={TRANSFER_ID: ["A1"]})),
    ):
        result = await svc.list_sent(c, USER_ID)

    assert result == [
        {
            "id": TRANSFER_ID,
            "booking_id": BOOKING_ID,
            "status": "pending",
            "used": False,
            "is_forward": True,
            "recipient_name": "9876543210",
            "event_title": "Event",
            "start_time": "2026-02-03T00:00:00+00:00",
            "venue_name": "Venue",
            "city": "Ahmedabad",
            "seats": ["A1"],
            "created_at": "2026-01-02T00:00:00+00:00",
        }
    ]


@pytest.mark.asyncio
async def test_list_available_formats_rows_and_pending_count():
    c = conn()
    c.fetch.return_value = [
        {
            "booking_id": BOOKING_ID,
            "event_title": "Event",
            "poster_url": "/poster.jpg",
            "start_time": datetime(2026, 3, 4, 18, 30, tzinfo=timezone.utc),
            "venue_name": "Venue",
            "city": "Surat",
            "seats": ["A1", "A2"],
            "pending_count": 1,
        }
    ]

    result = await svc.list_available(c, USER_ID)

    assert result == [
        {
            "booking_id": BOOKING_ID,
            "event_title": "Event",
            "poster_url": "/poster.jpg",
            "start_time": "2026-03-04T18:30:00+00:00",
            "venue_name": "Venue",
            "city": "Surat",
            "seats": ["A1", "A2"],
            "pending_count": 1,
        }
    ]


# ---------------------------------------------------------------------------
# Forward-transfer validation branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_forward_transfer_rejects_invalid_parent():
    with pytest.raises(svc.TransferError) as exc:
        await svc.forward_transfer(
            conn(),
            {"id": USER_ID},
            "not-a-uuid",
            [SEAT_ID],
            "ravi@example.com",
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_forward_transfer_rejects_empty_seats():
    with pytest.raises(svc.TransferError) as exc:
        await svc.forward_transfer(
            conn(),
            {"id": USER_ID},
            TRANSFER_ID,
            [],
            "ravi@example.com",
        )
    assert exc.value.status_code == 400
    assert "at least one seat" in exc.value.detail


@pytest.mark.asyncio
async def test_forward_transfer_rejects_invalid_seat_uuid():
    with pytest.raises(svc.TransferError) as exc:
        await svc.forward_transfer(
            conn(),
            {"id": USER_ID},
            TRANSFER_ID,
            ["bad-seat"],
            "ravi@example.com",
        )
    assert exc.value.status_code == 400
    assert "Invalid seat" in exc.value.detail


@pytest.mark.asyncio
async def test_forward_transfer_rejects_missing_parent():
    c = conn()
    c.fetchrow.return_value = None

    with pytest.raises(svc.TransferError) as exc:
        await svc.forward_transfer(
            c,
            {"id": USER_ID},
            TRANSFER_ID,
            [SEAT_ID],
            "ravi@example.com",
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_forward_transfer_rejects_unaccepted_parent():
    c = conn()
    c.fetchval.return_value = TRANSFER_ID
    c.fetchrow.return_value = {
        "to_user_id": USER_ID,
        "status": "pending",
        "is_used": False,
        "booking_id": BOOKING_ID,
    }

    with pytest.raises(svc.TransferError) as exc:
        await svc.forward_transfer(
            c,
            {"id": USER_ID},
            TRANSFER_ID,
            [SEAT_ID],
            "ravi@example.com",
        )
    assert exc.value.status_code == 400
    assert "accepted" in exc.value.detail


@pytest.mark.asyncio
async def test_forward_transfer_rejects_used_parent():
    c = conn()
    c.fetchval.return_value = TRANSFER_ID
    c.fetchrow.return_value = {
        "to_user_id": USER_ID,
        "status": "accepted",
        "is_used": True,
        "booking_id": BOOKING_ID,
    }

    with pytest.raises(svc.TransferError) as exc:
        await svc.forward_transfer(
            c,
            {"id": USER_ID},
            TRANSFER_ID,
            [SEAT_ID],
            "ravi@example.com",
        )
    assert exc.value.status_code == 400
    assert "already used" in exc.value.detail


# ---------------------------------------------------------------------------
# QR scanning branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_empty_token():
    with pytest.raises(svc.TransferError) as exc:
        await svc.scan_transfer_qr(conn(), {"id": USER_ID, "roles": ["admin"]}, "   ")
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_non_owner_non_admin():
    c = conn()
    c.fetchrow.return_value = {"id": TRANSFER_ID, "is_owner": False}

    with pytest.raises(svc.TransferError) as exc:
        await svc.scan_transfer_qr(c, {"id": USER_ID, "roles": []}, "qr-token")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_cancelled_ticket():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "is_owner": True,
        "booking_status": "cancelled",
        "ticket_status": "valid",
        "is_used": False,
    }

    with pytest.raises(svc.TransferError) as exc:
        await svc.scan_transfer_qr(c, {"id": USER_ID, "roles": []}, "qr-token")
    assert exc.value.status_code == 400
    assert "cancelled" in exc.value.detail


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_already_used():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "is_owner": True,
        "booking_status": "confirmed",
        "ticket_status": "valid",
        "is_used": True,
    }

    with pytest.raises(svc.TransferError) as exc:
        await svc.scan_transfer_qr(c, {"id": USER_ID, "roles": []}, "qr-token")
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_forwarded_away_seats():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "booking_id": BOOKING_ID,
        "is_owner": True,
        "booking_status": "confirmed",
        "ticket_status": "valid",
        "is_used": False,
    }

    with patch.object(svc, "_seats_by_transfer", new=AsyncMock(return_value={})):
        with pytest.raises(svc.TransferError) as exc:
            await svc.scan_transfer_qr(c, {"id": USER_ID, "roles": []}, "qr-token")

    assert exc.value.status_code == 400
    assert "forwarded" in exc.value.detail


@pytest.mark.asyncio
async def test_scan_transfer_qr_rejects_race_after_update():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "booking_id": BOOKING_ID,
        "is_owner": True,
        "booking_status": "confirmed",
        "ticket_status": "valid",
        "is_used": False,
        "user_name": "Ravi",
        "user_email": "ravi@example.com",
        "event_title": "Event",
        "venue_name": "Venue",
        "screen_name": "Screen",
        "start_time": None,
    }
    c.fetchval.return_value = None

    with patch.object(svc, "_seats_by_transfer", new=AsyncMock(return_value={TRANSFER_ID: ["A1"]})):
        with pytest.raises(svc.TransferError) as exc:
            await svc.scan_transfer_qr(c, {"id": USER_ID, "roles": []}, "qr-token")

    assert exc.value.status_code == 409
    assert "another scanner" in exc.value.detail


# ---------------------------------------------------------------------------
# Remaining service helpers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_has_accepted_transfers_returns_boolean():
    c = conn()
    c.fetchval.return_value = 1
    assert await svc.has_accepted_transfers(c, BOOKING_ID) is True
    c.fetchval.return_value = 0
    assert await svc.has_accepted_transfers(c, BOOKING_ID) is False


@pytest.mark.asyncio
async def test_received_ticket_data_rejects_invalid_uuid():
    with pytest.raises(svc.TransferError) as exc:
        await svc.received_ticket_data(conn(), USER_ID, "bad-id")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_received_ticket_data_rejects_missing_or_wrong_recipient():
    c = conn()
    c.fetchrow.return_value = None

    with pytest.raises(svc.TransferError) as exc:
        await svc.received_ticket_data(c, USER_ID, TRANSFER_ID)
    assert exc.value.status_code == 404

    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "to_user_id": OTHER_USER_ID,
        "status": "accepted",
    }
    with pytest.raises(svc.TransferError) as exc:
        await svc.received_ticket_data(c, USER_ID, TRANSFER_ID)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_received_ticket_data_rejects_cancelled_booking():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "to_user_id": USER_ID,
        "status": "accepted",
        "booking_status": "cancelled",
        "ticket_status": "valid",
    }

    with pytest.raises(svc.TransferError) as exc:
        await svc.received_ticket_data(c, USER_ID, TRANSFER_ID)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_received_ticket_data_rejects_forwarded_away_ticket():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "to_user_id": USER_ID,
        "status": "accepted",
        "booking_status": "confirmed",
        "ticket_status": "valid",
        "event_title": "Event",
        "venue_name": "Venue",
        "city": "Ahmedabad",
        "screen_name": "Screen",
        "start_time": datetime(2026, 4, 1, tzinfo=timezone.utc),
        "user_name": "Ravi",
        "user_email": "ravi@example.com",
        "sender_name": "Asha",
        "qr_token": "abc",
    }
    c.fetch.side_effect = [[], []]

    with pytest.raises(svc.TransferError) as exc:
        await svc.received_ticket_data(c, USER_ID, TRANSFER_ID)
    assert exc.value.status_code == 400
    assert "forwarded" in exc.value.detail


@pytest.mark.asyncio
async def test_received_ticket_data_success_with_seat_and_zone():
    c = conn()
    c.fetchrow.return_value = {
        "id": TRANSFER_ID,
        "to_user_id": USER_ID,
        "status": "accepted",
        "booking_status": "confirmed",
        "ticket_status": "valid",
        "event_title": "Event",
        "venue_name": "Venue",
        "city": "Ahmedabad",
        "screen_name": "Screen",
        "start_time": datetime(2026, 4, 1, tzinfo=timezone.utc),
        "user_name": "Ravi",
        "user_email": "ravi@example.com",
        "sender_name": "Asha",
        "qr_token": "abc",
    }
    c.fetch.side_effect = [
        [
            {
                "row_label": "A",
                "seat_number": 1,
                "seat_type": "standard",
                "price": Decimal("500"),
            }
        ],
        [
            {
                "name": "VIP",
                "quantity": 2,
                "unit_price": Decimal("300"),
            }
        ],
    ]

    result = await svc.received_ticket_data(c, USER_ID, TRANSFER_ID)

    assert result["transfer_id"] == TRANSFER_ID
    assert result["booking_id"] == TRANSFER_ID
    assert result["user_name"] == "Ravi (from Asha)"
    assert result["recipient_name"] == "Ravi"
    assert result["qr_data"] == "TICKETFLOW-T:abc"
    assert result["total_amount"] == 1100.0
    assert len(result["seats"]) == 2


@pytest.mark.asyncio
async def test_available_zone_quantities_and_zones_left():
    c = conn()
    c.fetch.side_effect = [
        [
            {"id": "z1", "name": "VIP", "quantity": 5, "allocated": 2},
            {"id": "z2", "name": "Regular", "quantity": 10, "allocated": 0},
        ],
        [
            {"id": "z1", "name": "VIP", "quantity": 5, "unit_price": Decimal("100"), "transferred": 2},
        ],
    ]

    available = await svc.available_zone_quantities(c, BOOKING_ID)
    left = await svc.zones_left_on_booking(c, BOOKING_ID)

    assert available == [
        {"booking_zone_id": "z1", "name": "VIP", "quantity": 5, "available": 3},
        {"booking_zone_id": "z2", "name": "Regular", "quantity": 10, "available": 10},
    ]
    assert left == [{"booking_zone_id": "z1", "name": "VIP", "quantity": 3, "unit_price": Decimal("100")}]


@pytest.mark.asyncio
async def test_seats_left_on_booking_filters_accepted_transfers():
    c = conn()
    c.fetch.return_value = [
        {"row_label": "A", "seat_number": 1, "transferred": False},
        {"row_label": "A", "seat_number": 2, "transferred": True},
        {"row_label": "B", "seat_number": 3, "transferred": False},
    ]

    total, remaining = await svc.seats_left_on_booking(c, BOOKING_ID)

    assert total == 3
    assert remaining == ["A1", "B3"]


@pytest.mark.asyncio
async def test_close_pending_for_booking_executes_expiry_and_close():
    c = conn()
    with patch.object(svc, "_expire_for_booking", new=AsyncMock()) as expire:
        await svc.close_pending_for_booking(c, BOOKING_ID)

    expire.assert_awaited_once_with(c, BOOKING_ID)
    c.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_release_parent_seats_rejects_invalid_parent_state():
    c = conn()
    c.fetchrow.return_value = None

    with pytest.raises(svc.TransferError) as exc:
        await svc._release_parent_seats(c, TRANSFER_ID, CHILD_ID)
    assert exc.value.status_code == 400

    c.fetchrow.return_value = {"status": "accepted", "is_used": False}
    c.fetchval.return_value = 1
    c.execute.return_value = "UPDATE 0"

    with pytest.raises(svc.TransferError) as exc:
        await svc._release_parent_seats(c, TRANSFER_ID, CHILD_ID)
    assert exc.value.status_code == 400
    assert "no longer held" in exc.value.detail
