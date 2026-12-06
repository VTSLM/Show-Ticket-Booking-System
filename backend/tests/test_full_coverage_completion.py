from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from services import ticket_transfer as tt
from services import transfer_email_service as te
from services import venue_review as vr
from routers import recommendations as rr
from services import dynamic_pricing as dp


# Reuse the established service/router tests so this file also exercises the
# normal paths already covered by the project suite.
from tests.test_ticket_transfers import *  # noqa: F401,F403,E402
from tests.test_transfer_forwarding import *  # noqa: F401,F403,E402
from tests.test_recommendations import *  # noqa: F401,F403,E402
from tests.test_venue_review_rules import *  # noqa: F401,F403,E402


UUID1 = "11111111-1111-1111-1111-111111111111"
UUID2 = "22222222-2222-2222-2222-222222222222"
UUID3 = "33333333-3333-3333-3333-333333333333"
UUID4 = "44444444-4444-4444-4444-444444444444"


# ---------------------------------------------------------------------------
# Dynamic pricing: make the last-minute test deterministic so the weekday
# off-peak rule cannot subtract 0.10 and mask the intended branch.
# ---------------------------------------------------------------------------
def test_full_dynamic_pricing_last_minute_and_peak_branches():
    now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    start = now + timedelta(hours=12)
    m, reasons = dp.compute_multiplier(start, 50, 100, now=now, event_type="concert")
    # 1.00 + filling-fast 0.10 + last-minute 0.15; using a live-event type
    # avoids the weekday movie off-peak adjustment.
    assert m == Decimal("1.25")
    assert "Filling fast" in reasons and "Last-minute" in reasons

    friday_evening = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
    m, reasons = dp.compute_multiplier(
        friday_evening,
        0,
        100,
        now=friday_evening - timedelta(hours=2),
        event_type="movie",
    )
    assert "Peak time" in reasons


# ---------------------------------------------------------------------------
# Router recommendations: all thin delegation/default branches.
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_full_recommendations_router_delegations_and_location_defaults(monkeypatch):
    assert rr._location(None, None, None) == (None, None, rr.DEFAULT_RADIUS_KM)
    assert rr._location(23.0, 72.0, 50) == (23.0, 72.0, 50)

    conn = object()
    monkeypatch.setattr(rr, "get_optional_user", AsyncMock(return_value={"id": "u"}))
    build = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(rr.rec, "build", build)
    assert await rr.get_recommendations(lat=23.0, lng=72.0, radius_km=50, auth=None, conn=conn) == {"ok": True}
    build.assert_awaited_once_with(conn, {"id": "u"}, 23.0, 72.0, 50)

    candidates = [{"event_id": UUID1, "title": "A"}]
    monkeypatch.setattr(rr.rec, "load_candidates", AsyncMock(return_value=candidates))
    monkeypatch.setattr(rr.rec, "trending", AsyncMock(return_value=candidates))
    monkeypatch.setattr(rr.rec, "card", lambda x: {"title": x["title"]})
    assert await rr.get_trending(lat=None, lng=None, radius_km=rr.DEFAULT_RADIUS_KM, conn=conn) == {
        "trending": [{"title": "A"}]
    }

    monkeypatch.setattr(rr.rec, "get_preferences", AsyncMock(return_value={"genres": []}))
    assert await rr.get_my_preferences({"id": "u"}, conn) == {"genres": []}

    body = rr.PreferencesBody(genres=["Crime"], artists=["Asha"], cities=["Ahmedabad"])
    save = AsyncMock(return_value={"genres": ["Crime"]})
    monkeypatch.setattr(rr.rec, "save_preferences", save)
    assert await rr.update_my_preferences(body, {"id": "u"}, conn) == {"genres": ["Crime"]}
    save.assert_awaited_once_with(conn, "u", ["Crime"], ["Asha"], ["Ahmedabad"])

    opts = AsyncMock(return_value={"genres": ["Crime"]})
    monkeypatch.setattr(rr.rec, "preference_options", opts)
    assert await rr.get_preference_options(conn) == {"genres": ["Crime"]}


# ---------------------------------------------------------------------------
# Venue-review service: this file was 0% in the full-suite report.
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_full_venue_review_claim_success_missing_and_conflict():
    class Conn:
        def __init__(self, row=None, exists=False):
            self.row = row
            self.exists = exists

        async def fetchrow(self, *args):
            return self.row

        async def fetchval(self, *args):
            return self.exists

    row = {
        "id": UUID1,
        "venue_id": UUID2,
        "status": "in_review",
        "reviewer_id": UUID3,
        "claim_expires_at": None,
        "version": 2,
    }
    result = await vr.claim_case(Conn(row=row), UUID1, UUID3, lease_minutes=15)
    assert result["status"] == "in_review"

    with pytest.raises(HTTPException) as exc:
        await vr.claim_case(Conn(row=None, exists=False), UUID1, UUID3)
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException) as exc:
        await vr.claim_case(Conn(row=None, exists=True), UUID1, UUID3)
    assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# Transfer email service: configuration, SMTP path, executor error and PDF
# failure paths.
# ---------------------------------------------------------------------------
def _transfer_email_payload():
    return {
        "sender_name": "Asha <Patel>",
        "recipient_name": "Ravi",
        "recipient_email": "ravi@example.com",
        "sender_email": "asha@example.com",
        "event_title": "Movie Night",
        "seats": ["A1", "B2"],
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "start_time": datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc),
        "status": "accepted",
        "booking_id": UUID4,
        "requested_share_paise": 12500,
        "invited": True,
    }


def test_full_transfer_email_sync_configured_and_pdf_attachment(monkeypatch):
    monkeypatch.setattr(te, "GMAIL_USER", "sender@example.com")
    monkeypatch.setattr(te, "GMAIL_APP_PASSWORD", "secret")

    class SMTP:
        def __init__(self, *args, **kwargs):
            self.sent = False

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def login(self, user, password):
            assert user == "sender@example.com"
            assert password == "secret"

        def sendmail(self, sender, recipient, message):
            self.sent = True
            assert sender == "sender@example.com"
            assert recipient == "ravi@example.com"
            assert "ticketflow_ticket.pdf" in message

    monkeypatch.setattr(te.smtplib, "SMTP_SSL", SMTP)
    te._send_sync("ravi@example.com", "Subject", "<p>body</p>", b"PDF")


def test_full_transfer_email_sync_unconfigured_is_noop(monkeypatch):
    monkeypatch.setattr(te, "GMAIL_USER", "")
    monkeypatch.setattr(te, "GMAIL_APP_PASSWORD", "")
    te._send_sync("ravi@example.com", "Subject", "body", None)


@pytest.mark.asyncio
async def test_full_transfer_email_received_and_response_senders(monkeypatch):
    transfer = _transfer_email_payload()
    send = AsyncMock()
    monkeypatch.setattr(te, "_send", send)

    await te.send_transfer_received_email(transfer)
    send.assert_awaited_once()
    assert send.await_args.args[0] == "ravi@example.com"
    send.reset_mock()

    await te.send_transfer_response_email(transfer)
    send.assert_awaited_once()
    assert send.await_args.args[0] == "asha@example.com"


@pytest.mark.asyncio
async def test_full_transfer_email_send_error_and_ticket_pdf_failure(monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise RuntimeError("SMTP down")

    monkeypatch.setattr(te, "_send_sync", boom)
    await te._send("ravi@example.com", "Subject", "body")
    assert "Transfer email failed" in capsys.readouterr().out

    monkeypatch.setattr(te, "ticket_pdf", lambda ticket: (_ for _ in ()).throw(RuntimeError("pdf")))
    send = AsyncMock()
    monkeypatch.setattr(te, "_send", send)
    ticket = {
        "event_title": "Movie Night",
        "recipient_name": "Ravi",
        "sender_name": "Asha",
        "seats": [{"row_label": "A", "seat_number": 1}],
        "venue_name": "PVR",
        "venue_city": "Ahmedabad",
        "start_time": datetime.now(timezone.utc),
        "user_email": "ravi@example.com",
        "qr_data": "qr",
    }
    await te.send_ticket_ready_email(ticket)
    send.assert_awaited_once()
    assert send.await_args.args[3] is None


# ---------------------------------------------------------------------------
# Ticket-transfer service uncovered branches.
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_full_ticket_transfer_helpers_and_booking_view(monkeypatch):
    assert tt._started(None) is False
    assert tt._started(datetime.now(timezone.utc) + timedelta(days=1)) is False
    assert tt._started(datetime.now(timezone.utc) - timedelta(seconds=1)) is True
    assert tt._started(datetime.utcnow() - timedelta(seconds=1)) is True

    class Conn:
        def __init__(self):
            self.fetch_calls = 0

        async def fetchrow(self, query, *args):
            if "FROM bookings" in query:
                return {
                    "user_id": UUID1,
                    "event_title": "Movie",
                    "start_time": datetime.now(timezone.utc) + timedelta(days=1),
                    "status": "confirmed",
                    "ticket_status": "active",
                    "ticket_used": False,
                    "venue_name": "PVR",
                    "city": "Ahmedabad",
                    "screen_name": "1",
                    "owner_name": "Asha",
                    "owner_email": "a@example.com",
                }
            return None

        async def fetch(self, query, *args):
            self.fetch_calls += 1
            if "FROM booking_seats" in query:
                return [
                    {
                        "booking_seat_id": UUID2,
                        "row_label": "A",
                        "seat_number": 1,
                        "seat_type": "regular",
                        "unit_price": 200,
                        "transfer_id": None,
                        "transfer_status": None,
                    }
                ]
            return []

        async def execute(self, *args):
            return "UPDATE 0"

    conn = Conn()
    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())
    monkeypatch.setattr(tt, "_seats_by_transfer", AsyncMock(return_value={}))
    monkeypatch.setattr(tt, "available_zone_quantities", AsyncMock(return_value=[{"name": "Gold", "available": 2}]))
    result = await tt.booking_transfer_view(conn, UUID1, UUID1)
    assert result["can_transfer"] is True
    assert result["seats"][0]["state"] == "yours"

    with pytest.raises(tt.TransferError):
        await tt.booking_transfer_view(conn, UUID1, "bad-id")


@pytest.mark.asyncio
async def test_full_ticket_transfer_quote_demo_share_paths():
    class Conn:
        def __init__(self, row):
            self.row = row

        async def fetchrow(self, *args):
            return self.row

    good = {"transaction_id": "pay_ABC123", "captured_paise": 1000, "amount": 500}
    assert await tt.quote_demo_share(Conn(good), UUID1) == good
    for bad in [
        None,
        {"transaction_id": "bad", "captured_paise": 1000, "amount": 500},
        {"transaction_id": "pay_OK", "captured_paise": 1000, "amount": None},
        {"transaction_id": "pay_OK", "captured_paise": 1000, "amount": 50},
        {"transaction_id": "pay_OK", "captured_paise": 100, "amount": 200},
    ]:
        with pytest.raises(tt.TransferError) as exc:
            await tt.quote_demo_share(Conn(bad), UUID1)
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_full_ticket_transfer_load_for_update_and_expire(monkeypatch):
    class Conn:
        def __init__(self, vals, row=None):
            self.vals = iter(vals)
            self.row = row

        async def fetchval(self, *args):
            return next(self.vals)

        async def fetchrow(self, *args):
            return self.row

    assert await tt._load_for_update(Conn([]), "bad") is None
    assert await tt._load_for_update(Conn([None]), UUID1) is None
    assert await tt._load_for_update(Conn([UUID2, UUID3, UUID1], row={"id": UUID1, "status": "pending"}), UUID1) == {
        "id": UUID1,
        "status": "pending",
    }
    assert await tt._load_for_update(Conn([UUID2, UUID3, None], row=None), UUID1) is None

    monkeypatch.setattr(tt, "_expire_transfers", AsyncMock())
    conn = MagicMock()
    await tt.expire_pending_transfers(conn)
    tt._expire_transfers.assert_awaited_once_with(conn)


@pytest.mark.asyncio
async def test_full_ticket_transfer_list_sent_available_and_accepted(monkeypatch):
    now = datetime.now(timezone.utc)
    row = {
        "id": UUID1,
        "booking_id": UUID2,
        "status": "pending",
        "is_used": False,
        "parent_transfer_id": None,
        "recipient_contact": "ravi@example.com",
        "recipient_name": None,
        "event_title": "Movie",
        "start_time": now,
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "created_at": now,
    }
    available = {
        "booking_id": UUID3,
        "event_title": "Show",
        "poster_url": None,
        "start_time": now,
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "seats": ["A1"],
        "pending_count": 1,
    }

    class Conn:
        async def fetch(self, query, *args):
            if "FROM ticket_transfers tt" in query:
                return [row]
            return [available]

    monkeypatch.setattr(tt, "_expire_for_user", AsyncMock())
    monkeypatch.setattr(tt, "_seats_by_transfer", AsyncMock(return_value={str(UUID1): ["A1"]}))
    sent = await tt.list_sent(Conn(), UUID1)
    assert sent[0]["recipient_name"] == "ravi@example.com"
    assert sent[0]["seats"] == ["A1"]

    out = await tt.list_available(Conn(), UUID1)
    assert out[0]["booking_id"] == str(UUID3)
    assert out[0]["pending_count"] == 1


@pytest.mark.asyncio
async def test_full_ticket_transfer_create_demo_payment_and_recipient_error(monkeypatch):
    sender = {"id": UUID1, "name": "Asha"}

    class Conn:
        def transaction(self):
            return _AsyncCtx(self)

        async def fetchrow(self, query, *args):
            if "FOR UPDATE" in query:
                return {"id": UUID2}
            return {
                "user_id": UUID1,
                "event_title": "Movie",
                "start_time": datetime.now(timezone.utc) + timedelta(days=1),
                "status": "confirmed",
                "ticket_status": "active",
                "ticket_used": False,
                "venue_name": "PVR",
                "city": "Ahmedabad",
                "screen_name": "1",
                "owner_name": "Asha",
                "owner_email": "a@example.com",
            }

        async def fetch(self, *args):
            return [{"id": UUID3, "row_label": "A", "seat_number": 1}]

        async def fetchval(self, *args):
            return UUID4

        async def execute(self, *args):
            return "INSERT 0 1"

    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())
    monkeypatch.setattr(
        tt,
        "find_recipient",
        AsyncMock(return_value={"id": UUID2, "name": "Ravi", "email": "ravi@example.com", "status": "active"}),
    )
    monkeypatch.setattr(tt, "quote_demo_share", AsyncMock(return_value={"amount": 250}))
    notify = AsyncMock()
    monkeypatch.setattr(tt, "_notify_transfer", notify)
    result = await tt.create_transfer(Conn(), sender, UUID3, [UUID2], "ravi@example.com", request_demo_payment=True)
    assert result["requested_share_paise"] == 250
    assert notify.await_count == 2
    assert notify.await_args_list[1].args[2] == "transfer.payment_requested"

    # A non-404 recipient failure must be re-raised rather than converted to an invite.
    monkeypatch.setattr(tt, "find_recipient", AsyncMock(side_effect=tt.TransferError(409, "ambiguous")))
    with pytest.raises(tt.TransferError) as exc:
        await tt.create_transfer(Conn(), sender, UUID3, [UUID2], "ravi@example.com")
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_full_ticket_transfer_forward_block_and_email_fallback(monkeypatch):
    sender = {"id": UUID1, "name": "Asha"}
    conn = MagicMock()
    conn.transaction = lambda: _AsyncCtx(conn)
    parent = {"id": UUID2, "to_user_id": UUID1, "status": "accepted", "is_used": False, "booking_id": UUID3}
    monkeypatch.setattr(tt, "_load_for_update", AsyncMock(return_value=parent))
    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())
    monkeypatch.setattr(tt, "find_recipient", AsyncMock(side_effect=tt.TransferError(404, "not found")))
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": UUID1,
            "event_title": "Movie",
            "start_time": datetime.now(timezone.utc) + timedelta(days=1),
            "status": "cancelled",
            "ticket_status": "active",
            "ticket_used": False,
            "venue_name": "PVR",
            "city": "Ahmedabad",
            "screen_name": "1",
            "owner_name": "Asha",
            "owner_email": "a@example.com",
        }
    )
    with pytest.raises(tt.TransferError) as exc:
        await tt.forward_transfer(conn, sender, UUID2, [UUID3], "ravi@example.com")
    assert exc.value.status_code == 400

    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": UUID1,
            "event_title": "Movie",
            "start_time": datetime.now(timezone.utc) + timedelta(days=1),
            "status": "confirmed",
            "ticket_status": "active",
            "ticket_used": False,
            "venue_name": "PVR",
            "city": "Ahmedabad",
            "screen_name": "1",
            "owner_name": "Asha",
            "owner_email": "a@example.com",
        }
    )
    conn.fetch = AsyncMock(return_value=[{"booking_seat_id": UUID3, "row_label": "A", "seat_number": 1}])
    conn.fetchval = AsyncMock(return_value=UUID4)
    conn.execute = AsyncMock(return_value="INSERT 0 1")
    monkeypatch.setattr(tt, "_notify_transfer", AsyncMock())
    result = await tt.forward_transfer(conn, sender, UUID2, [UUID3], "ravi@example.com")
    assert result["invited"] is True
    assert result["recipient_email"] == "ravi@example.com"


@pytest.mark.asyncio
async def test_full_ticket_transfer_forward_validation_and_email_fallback(monkeypatch):
    sender = {"id": UUID1, "name": "Asha"}
    conn = MagicMock()
    conn.transaction = lambda: _AsyncCtx(conn)

    with pytest.raises(tt.TransferError) as exc:
        await tt.forward_transfer(conn, sender, "bad", [UUID2], "ravi@example.com")
    assert exc.value.status_code == 404
    with pytest.raises(tt.TransferError) as exc:
        await tt.forward_transfer(conn, sender, UUID1, [], "ravi@example.com")
    assert exc.value.status_code == 400
    with pytest.raises(tt.TransferError) as exc:
        await tt.forward_transfer(conn, sender, UUID1, ["bad"], "ravi@example.com")
    assert exc.value.status_code == 400

    parent = {"id": UUID1, "to_user_id": UUID1, "status": "accepted", "is_used": False, "booking_id": UUID2}
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(tt, "_load_for_update", AsyncMock(return_value=parent))
        monkeypatch.setattr(tt, "find_recipient", AsyncMock(side_effect=tt.TransferError(404, "not found")))
        monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())
        booking = {
            "user_id": UUID1,
            "event_title": "Movie",
            "start_time": datetime.now(timezone.utc) + timedelta(days=1),
            "status": "confirmed",
            "ticket_status": "active",
            "ticket_used": False,
            "venue_name": "PVR",
            "city": "Ahmedabad",
            "screen_name": "1",
            "owner_name": "Asha",
            "owner_email": "a@example.com",
        }
        conn.fetchrow = AsyncMock(return_value=booking)
        conn.fetch = AsyncMock(return_value=[])
        with pytest.raises(tt.TransferError) as exc:
            await tt.forward_transfer(conn, sender, UUID1, [UUID2], "ravi@example.com")
        assert "aren't yours" in exc.value.detail
    finally:
        monkeypatch.undo()


class _AsyncCtx:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, *args):
        return False


@pytest.mark.asyncio
async def test_full_ticket_transfer_scan_and_received_data_edge_paths(monkeypatch):
    class Conn:
        def __init__(self, row=None, updated=None, fetch_rows=None):
            self.row = row
            self.updated = updated
            self.fetch_rows = list(fetch_rows or [])

        async def fetchrow(self, *args):
            return self.row

        async def fetchval(self, *args):
            return self.updated

        async def fetch(self, *args):
            if self.fetch_rows:
                return self.fetch_rows.pop(0)
            return []

    with pytest.raises(tt.TransferError) as exc:
        await tt.scan_transfer_qr(Conn(), {"id": UUID1}, "")
    assert exc.value.status_code == 400

    row = {
        "id": UUID2,
        "booking_id": UUID3,
        "to_user_id": UUID1,
        "status": "accepted",
        "qr_token": "q",
        "booking_status": "confirmed",
        "ticket_status": "active",
        "event_title": "Movie",
        "start_time": datetime.now(timezone.utc),
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "screen_name": "1",
        "user_name": "Ravi",
        "user_email": "ravi@example.com",
        "is_owner": True,
        "is_used": False,
    }
    monkeypatch.setattr(tt, "_seats_by_transfer", AsyncMock(return_value={str(UUID2): ["A1"]}))
    with pytest.raises(tt.TransferError) as exc:
        await tt.scan_transfer_qr(Conn(row=row, updated=None), {"id": UUID1, "roles": []}, "q")
    assert exc.value.status_code == 409

    with pytest.raises(tt.TransferError) as exc:
        await tt.received_ticket_data(Conn(), UUID1, "bad")
    assert exc.value.status_code == 404

    data_row = {
        "id": UUID2,
        "to_user_id": UUID1,
        "status": "accepted",
        "qr_token": "q",
        "booking_id": UUID3,
        "booking_status": "confirmed",
        "ticket_status": "active",
        "event_title": "Movie",
        "start_time": datetime.now(timezone.utc),
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "screen_name": "1",
        "user_name": "Ravi",
        "user_email": "ravi@example.com",
        "sender_name": "Asha",
    }
    with pytest.raises(tt.TransferError) as exc:
        await tt.received_ticket_data(Conn(row=data_row, fetch_rows=[[], []]), UUID1, UUID2)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_full_ticket_transfer_seats_by_transfer_zone_rows_and_available_zones():
    class Conn:
        def __init__(self):
            self.calls = 0

        async def fetch(self, query, *args):
            self.calls += 1
            if self.calls == 1:
                return [{"transfer_id": UUID1, "row_label": "A", "seat_number": 1, "seat_type": "regular"}]
            return [{"transfer_id": UUID1, "name": "Gold", "quantity": 2}]

    result = await tt._seats_by_transfer(Conn(), [UUID1], active_only=True)
    assert result[str(UUID1)] == ["A1", "Gold × 2"]

    class ZoneConn:
        async def fetch(self, *args):
            return [{"id": UUID2, "name": "Gold", "quantity": 5, "allocated": 2}]

    zones = await tt.available_zone_quantities(ZoneConn(), UUID1)
    assert zones == [{"booking_zone_id": UUID2, "name": "Gold", "quantity": 5, "available": 3}]


@pytest.mark.asyncio
async def test_full_ticket_transfer_misc_small_helpers(monkeypatch):
    class Conn:
        async def fetchval(self, *args):
            return True

        async def execute(self, *args):
            return "UPDATE 1"

        async def fetch(self, *args):
            return [
                {"row_label": "A", "seat_number": 1, "transferred": False},
                {"row_label": "B", "seat_number": 2, "transferred": True},
            ]

    assert await tt.has_accepted_transfers(Conn(), UUID1) is True
    assert await tt.seats_left_on_booking(Conn(), UUID1) == (2, ["A1"])

    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())
    await tt.close_pending_for_booking(Conn(), UUID1)

    assert tt.looks_like_email("a@b.com") is True
    assert tt.looks_like_email("a@.com") is False
    assert tt.looks_like_email("a@b..com") is False
