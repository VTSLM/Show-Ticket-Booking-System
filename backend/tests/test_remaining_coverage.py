import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException


class FakeConn:
    def __init__(self, fetchrow_values=None, fetch_values=None, fetchval_values=None, execute_values=None):
        self.fetchrow = AsyncMock(side_effect=list(fetchrow_values or []))
        self.fetch = AsyncMock(side_effect=list(fetch_values or []))
        self.fetchval = AsyncMock(side_effect=list(fetchval_values or []))
        self.execute = AsyncMock(side_effect=list(execute_values or []))

    @asynccontextmanager
    async def transaction(self):
        yield self


def _review_user(role="customer", uid=None):
    return {
        "id": uid or uuid.uuid4(),
        "name": "User",
        "email": "u@example.com",
        "roles": [role] if role else [],
        "is_verified": True,
        "publication": "Pub",
        "avatar_url": None,
        "bio": "Bio",
    }


def _review_row(review_id, user_id, event_id, **kw):
    now = datetime.now(timezone.utc)
    row = {
        "id": review_id,
        "event_id": event_id,
        "user_id": user_id,
        "rating": 8,
        "headline": "Great",
        "content": "This is a sufficiently long review content with enough words for critic validation.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "scheduled_for": None,
        "published_at": now,
        "updated_at": now,
        "version": 1,
        "is_scheduled": False,
    }
    row.update(kw)
    return row


# ---------------------------------------------------------------------------
# main.py background workers
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_main_cleanup_worker_releases_seats_and_runs_services(monkeypatch):
    import main

    class Conn:
        async def fetch(self, *args):
            return [
                {
                    "id": uuid.UUID("11111111-1111-1111-1111-111111111111"),
                    "show_id": uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
                },
                {
                    "id": uuid.UUID("22222222-2222-2222-2222-222222222222"),
                    "show_id": uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
                },
            ]

    class Acquire:
        async def __aenter__(self):
            return Conn()

        async def __aexit__(self, *args):
            return False

    class Pool:
        def acquire(self):
            return Acquire()

    monkeypatch.setattr(main, "get_pool", AsyncMock(return_value=Pool()))
    monkeypatch.setattr(main, "expire_pending_transfers", AsyncMock())
    monkeypatch.setattr(main, "reconcile_pending", AsyncMock())
    monkeypatch.setattr(main, "deliver_pending", AsyncMock())

    _manager = main.__dict__["routers"] if "routers" in main.__dict__ else None
    from routers import seats

    broadcast = AsyncMock()
    monkeypatch.setattr(seats.manager, "broadcast", broadcast)

    calls = {"n": 0}

    async def sleep(_):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise asyncio.CancelledError()

    monkeypatch.setattr(main.asyncio, "sleep", sleep)

    with pytest.raises(asyncio.CancelledError):
        await main._cleanup_expired_locks()
    broadcast.assert_awaited_once()
    main.expire_pending_transfers.assert_awaited_once()
    main.reconcile_pending.assert_awaited_once()
    main.deliver_pending.assert_awaited_once()


@pytest.mark.asyncio
async def test_main_cleanup_worker_exception_path(monkeypatch):
    import main

    calls = {"n": 0}

    async def sleep(_):
        calls["n"] += 1
        if calls["n"] == 1:
            raise asyncio.CancelledError()

    # Make get_pool fail after the first sleep. The next sleep is reached by
    # the exception handler and then cancels the worker.
    async def bad_pool():
        raise RuntimeError("db down")

    # First sleep must return so get_pool executes; second sleep cancels.
    calls = {"n": 0}

    async def sleep2(_):
        calls["n"] += 1
        if calls["n"] == 2:
            raise asyncio.CancelledError()

    monkeypatch.setattr(main.asyncio, "sleep", sleep2)
    monkeypatch.setattr(main, "get_pool", bad_pool)
    with pytest.raises(asyncio.CancelledError):
        await main._cleanup_expired_locks()


@pytest.mark.asyncio
async def test_main_listener_notify_and_exception_paths(monkeypatch):
    import main
    from routers import seats

    captured = {}

    class Conn:
        async def add_listener(self, channel, callback):
            captured["callback"] = callback

        async def remove_listener(self, channel, callback):
            captured["removed"] = callback

    class Acquire:
        async def __aenter__(self):
            return Conn()

        async def __aexit__(self, *args):
            return False

    class Pool:
        def acquire(self):
            return Acquire()

    monkeypatch.setattr(main, "get_pool", AsyncMock(return_value=Pool()))
    broadcast = AsyncMock()
    monkeypatch.setattr(seats.manager, "broadcast", broadcast)
    created = []
    monkeypatch.setattr(main.asyncio, "create_task", lambda coro: created.append(coro))

    calls = {"n": 0}

    async def sleep(_):
        calls["n"] += 1
        if calls["n"] == 1:
            cb = captured["callback"]
            cb(None, 1, "seat_events", '{"instance_id":"other","show_id":"show-1","message":{"type":"release"}}')
            cb(None, 1, "seat_events", "not-json")
        else:
            raise asyncio.CancelledError()

    monkeypatch.setattr(main.asyncio, "sleep", sleep)
    await main._listen_seat_events()
    assert captured["removed"] is captured["callback"]
    assert len(created) == 1
    created[0].close()


@pytest.mark.asyncio
async def test_main_listener_generic_exception_path(monkeypatch):
    import main

    calls = {"n": 0}

    async def bad_pool():
        raise RuntimeError("db down")

    async def sleep(_):
        calls["n"] += 1
        if calls["n"] == 2:
            raise asyncio.CancelledError()

    monkeypatch.setattr(main, "get_pool", bad_pool)
    monkeypatch.setattr(main.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await main._listen_seat_events()


# ---------------------------------------------------------------------------
# routers/reviews.py remaining branches
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_reviews_submit_remaining_validation_and_unique_violation():
    import asyncpg
    import routers.reviews as r
    from schemas.reviews import CreateReviewRequest

    eid, uid, rid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    critic = _review_user("critic", uid)
    user = _review_user("customer", uid)
    good = "This critic review contains comfortably more than ten words for validation."

    # CRITIC_MAX_WORDS branch (589-592).
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(HTTPException) as exc:
        await r.submit_review(
            CreateReviewRequest(event_id=eid, rating=8, headline="Good", content="word " * (r.CRITIC_MAX_WORDS + 1)),
            critic,
            conn,
        )
    assert exc.value.status_code == 400

    # Invalid critic media URL branch (594-597).
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(HTTPException) as exc:
        await r.submit_review(
            CreateReviewRequest(event_id=eid, rating=8, headline="Good", content=good, media_url="ftp://bad"),
            critic,
            conn,
        )
    assert exc.value.status_code == 400

    # Draft + schedule branch (605).
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(HTTPException) as exc:
        await r.submit_review(
            CreateReviewRequest(
                event_id=eid,
                rating=8,
                headline="Good",
                content=good,
                is_draft=True,
                scheduled_for=datetime.now(timezone.utc) + timedelta(minutes=10),
            ),
            critic,
            conn,
        )
    assert exc.value.status_code == 400

    # UniqueViolationError branch (643-646).
    row = {
        "id": rid,
        "event_id": eid,
        "rating": 8,
        "headline": "H",
        "content": "A sufficiently long audience review for this test.",
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "scheduled_for": None,
        "version": 1,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    conn = FakeConn(fetchrow_values=[{"id": eid}, None, row])
    conn.execute.side_effect = asyncpg.UniqueViolationError("duplicate")
    with pytest.raises(HTTPException) as exc:
        await r.submit_review(
            CreateReviewRequest(event_id=eid, rating=8, headline="Good", content=row["content"]),
            user,
            conn,
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_reviews_update_remaining_state_branches():
    import routers.reviews as r
    from schemas.reviews import UpdateReviewRequest

    rid, uid, eid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    critic = _review_user("critic", uid)
    user = _review_user("customer", uid)

    # Invalid critic media URL branch (751-754).
    current = _review_row(rid, uid, eid, is_draft=True, is_scheduled=False)
    conn = FakeConn(fetchrow_values=[current])
    with pytest.raises(HTTPException) as exc:
        await r.update_review(
            rid,
            UpdateReviewRequest(
                content="This updated critic review has enough words to pass validation.",
                media_url="ftp://bad",
            ),
            critic,
            conn,
        )
    assert exc.value.status_code == 400

    # A draft cannot be scheduled (775).
    current = _review_row(rid, uid, eid, is_draft=True, is_scheduled=False)
    conn = FakeConn(fetchrow_values=[current])
    with pytest.raises(HTTPException) as exc:
        await r.update_review(
            rid,
            UpdateReviewRequest(is_draft=True, scheduled_for=now + timedelta(minutes=10)),
            critic,
            conn,
        )
    assert exc.value.status_code == 400

    # Scheduled review can be turned back into a draft (780-781).
    scheduled = _review_row(
        rid,
        uid,
        eid,
        is_draft=False,
        is_scheduled=True,
        scheduled_for=now + timedelta(hours=1),
        published_at=now + timedelta(hours=1),
    )
    updated = dict(scheduled, is_draft=True, scheduled_for=None, version=1)
    conn = FakeConn(fetchrow_values=[scheduled, updated])
    result = await r.update_review(rid, UpdateReviewRequest(is_draft=True), user, conn)
    assert result.is_draft is True

    # A published review cannot be scheduled (790).
    public = _review_row(rid, uid, eid, is_draft=False, is_scheduled=False, scheduled_for=None)
    conn = FakeConn(fetchrow_values=[public])
    with pytest.raises(HTTPException) as exc:
        await r.update_review(
            rid,
            UpdateReviewRequest(scheduled_for=now + timedelta(minutes=10)),
            critic,
            conn,
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_reviews_revert_unauthorized_branch():
    import routers.reviews as r

    rid, uid, other_uid, vid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    review = {"id": rid, "user_id": other_uid, "version": 1}
    conn = FakeConn(fetchrow_values=[review])
    with pytest.raises(HTTPException) as exc:
        await r.revert_review_version(rid, vid, _review_user("customer", uid), conn)
    assert exc.value.status_code == 403


# ---------------------------------------------------------------------------
# services/event_images.py
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_event_images_upload_failure_branch(monkeypatch):
    import services.event_images as e

    monkeypatch.setattr(e, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(e, "SUPABASE_SERVICE_KEY", "secret")

    class Resp:
        def __init__(self, status_code, text=""):
            self.status_code = status_code
            self.text = text

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, *args, **kwargs):
            return Resp(200)

        async def post(self, *args, **kwargs):
            return Resp(500, "storage failed")

    monkeypatch.setattr(e.httpx, "AsyncClient", lambda **kwargs: Client())
    with pytest.raises(e.EventImageError) as exc:
        await e.upload_event_image(str(uuid.uuid4()), "poster", b"jpeg")
    assert "Could not save" in str(exc.value)


# ---------------------------------------------------------------------------
# services/ticket_transfer.py remaining branches
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_ticket_transfer_booking_view_missing_and_all_sent(monkeypatch):
    from services import ticket_transfer as tt

    # Line 242: booking exists but belongs to another user.
    conn = FakeConn(fetchrow_values=[{"user_id": "other-user"}])
    with pytest.raises(tt.TransferError) as exc:
        await tt.booking_transfer_view(conn, "my-user", str(uuid.uuid4()))
    assert exc.value.status_code == 404

    # Line 289: no seat is in the "yours" state and no zone quantity is available.
    booking_id = str(uuid.uuid4())
    booking = {
        "user_id": "my-user",
        "event_title": "Movie",
        "start_time": datetime.now(timezone.utc) + timedelta(days=1),
        "status": "confirmed",
        "ticket_status": "active",
        "ticket_used": False,
    }
    seat_rows = [
        {
            "booking_seat_id": uuid.uuid4(),
            "row_label": "A",
            "seat_number": 1,
            "seat_type": "regular",
            "unit_price": 100,
            "transfer_id": uuid.uuid4(),
            "transfer_status": "pending",
        }
    ]
    transfer_rows = []
    conn = FakeConn(fetchrow_values=[booking], fetch_values=[seat_rows, transfer_rows])
    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())
    monkeypatch.setattr(tt, "_seats_by_transfer", AsyncMock(return_value={}))
    monkeypatch.setattr(tt, "available_zone_quantities", AsyncMock(return_value=[]))

    result = await tt.booking_transfer_view(conn, "my-user", booking_id)
    assert result["can_transfer"] is False
    assert result["reason"] == "All seats on this booking have been sent to friends"


@pytest.mark.asyncio
async def test_ticket_transfer_invalid_zone_quantity_branch():
    from services import ticket_transfer as tt

    sender = {"id": uuid.uuid4(), "name": "Asha"}
    conn = FakeConn()
    zone = {"booking_zone_id": str(uuid.uuid4()), "quantity": 0}
    with pytest.raises(tt.TransferError) as exc:
        await tt.create_transfer(conn, sender, str(uuid.uuid4()), [], "ravi@example.com", [zone])
    assert exc.value.status_code == 400
    assert exc.value.detail == "Invalid zone quantity"


@pytest.mark.asyncio
async def test_ticket_transfer_forward_email_not_registered_fallback(monkeypatch):
    from services import ticket_transfer as tt

    sender_id = uuid.uuid4()
    parent_id = uuid.uuid4()
    booking_id = uuid.uuid4()
    seat_id = uuid.uuid4()
    sender = {"id": sender_id, "name": "Asha"}
    parent = {
        "id": parent_id,
        "to_user_id": sender_id,
        "status": "accepted",
        "is_used": False,
        "booking_id": booking_id,
    }
    booking = {
        "user_id": sender_id,
        "event_title": "Movie",
        "start_time": datetime.now(timezone.utc) + timedelta(days=1),
        "status": "confirmed",
        "ticket_status": "active",
        "ticket_used": False,
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "screen_name": "1",
        "owner_name": "Asha",
        "owner_email": "asha@example.com",
    }

    conn = FakeConn(fetchrow_values=[booking], fetch_values=[[]], fetchval_values=[])
    conn.transaction = lambda: _Transaction(conn)
    monkeypatch.setattr(tt, "_load_for_update", AsyncMock(return_value=parent))
    monkeypatch.setattr(tt, "find_recipient", AsyncMock(side_effect=tt.TransferError(404, "not found")))
    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())

    with pytest.raises(tt.TransferError) as exc:
        await tt.forward_transfer(conn, sender, str(parent_id), [str(seat_id)], "ravi@example.com")
    assert exc.value.status_code == 400
    assert "aren't yours" in exc.value.detail


class _Transaction:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, *args):
        return False


@pytest.mark.asyncio
async def test_ticket_transfer_forward_recipient_error_is_reraised(monkeypatch):
    """Cover the non-fallback branch at ticket_transfer.py:864."""
    from services import ticket_transfer as tt

    sender_id = uuid.uuid4()
    parent_id = uuid.uuid4()
    booking_id = uuid.uuid4()
    seat_id = uuid.uuid4()
    sender = {"id": sender_id, "name": "Asha"}
    parent = {
        "id": parent_id,
        "to_user_id": sender_id,
        "status": "accepted",
        "is_used": False,
        "booking_id": booking_id,
    }
    booking = {
        "user_id": sender_id,
        "event_title": "Movie",
        "start_time": datetime.now(timezone.utc) + timedelta(days=1),
        "status": "confirmed",
        "ticket_status": "active",
        "ticket_used": False,
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "screen_name": "1",
        "owner_name": "Asha",
        "owner_email": "asha@example.com",
    }

    conn = FakeConn(fetchrow_values=[booking], fetch_values=[[]], fetchval_values=[])
    conn.transaction = lambda: _Transaction(conn)
    monkeypatch.setattr(tt, "_load_for_update", AsyncMock(return_value=parent))
    monkeypatch.setattr(
        tt,
        "find_recipient",
        AsyncMock(side_effect=tt.TransferError(500, "recipient lookup failed")),
    )
    monkeypatch.setattr(tt, "_expire_for_booking", AsyncMock())

    with pytest.raises(tt.TransferError) as exc:
        await tt.forward_transfer(
            conn,
            sender,
            str(parent_id),
            [str(seat_id)],
            "ravi@example.com",
        )

    assert exc.value.status_code == 500
    assert exc.value.detail == "recipient lookup failed"
