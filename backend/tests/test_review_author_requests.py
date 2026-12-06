"""A reader can send a personal request to a review's author."""
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from routers import review_author_requests as router
from services import review_author_requests as svc

AUTHOR = uuid.uuid4()
READER = uuid.uuid4()
REVIEW = uuid.uuid4()
EVENT = uuid.uuid4()
REQUEST = uuid.uuid4()


def _conn():
    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=AsyncMock())
    return conn


def _review(**kw):
    row = {"id": REVIEW, "user_id": AUTHOR, "event_id": EVENT, "event_title": "Movie", "is_public": True}
    row.update(kw)
    return row


def _notification(conn):
    """The (user_id, event_name, payload) of the notification written."""
    for call in conn.execute.await_args_list:
        if "INSERT INTO notifications" in call.args[0]:
            return call.args[1], call.args[2], json.loads(call.args[3])
    raise AssertionError("no notification written")


# ── sending a request ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_request_is_saved_and_the_author_is_notified():
    conn = _conn()
    conn.fetchrow.side_effect = [
        _review(),
        {"id": REQUEST, "status": "open", "created_at": datetime.now(timezone.utc)},
    ]
    reader = {"id": READER, "name": "Riya"}

    out = await svc.create_request(conn, REVIEW, reader, "  Please hide the spoiler  ")

    assert out["id"] == str(REQUEST) and out["status"] == "open"
    saved = conn.fetchrow.await_args_list[1].args
    assert saved[1:] == (REVIEW, READER, "Please hide the spoiler")
    user, event_name, payload = _notification(conn)
    assert user == str(AUTHOR)
    assert event_name == "review.author_request"
    assert payload["requester_name"] == "Riya"
    assert payload["message"] == "Please hide the spoiler"
    assert payload["event_id"] == str(EVENT)


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["", "   ", None])
async def test_empty_message_is_rejected(message):
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.create_request(_conn(), REVIEW, {"id": READER}, message)
    assert err.value.status_code == 400


@pytest.mark.asyncio
async def test_too_long_message_is_rejected():
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.create_request(_conn(), REVIEW, {"id": READER}, "x" * (svc.MESSAGE_MAX + 1))
    assert err.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("row", [None, _review(is_public=False)])
async def test_missing_draft_or_scheduled_review_looks_like_it_does_not_exist(row):
    conn = _conn()
    conn.fetchrow.return_value = row
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.create_request(conn, REVIEW, {"id": READER}, "hello")
    assert err.value.status_code == 404


@pytest.mark.asyncio
async def test_you_cannot_send_a_request_on_your_own_review():
    conn = _conn()
    conn.fetchrow.return_value = _review()
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.create_request(conn, REVIEW, {"id": AUTHOR}, "hello")
    assert err.value.status_code == 400


@pytest.mark.asyncio
async def test_second_request_for_the_same_review_is_a_conflict_and_sends_nothing():
    import asyncpg

    conn = _conn()
    conn.fetchrow.side_effect = [_review(), asyncpg.UniqueViolationError()]
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.create_request(conn, REVIEW, {"id": READER}, "again")
    assert err.value.status_code == 409
    conn.execute.assert_not_awaited()


# ── what the author sees ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_author_lists_requests_about_their_own_review():
    conn = _conn()
    conn.fetch.return_value = [
        {"id": REQUEST, "message": "hi", "status": "open", "reply": None,
         "created_at": "t", "responded_at": None, "requester_name": "Riya"},
    ]
    out = await svc.list_for_author(conn, AUTHOR, EVENT)
    assert out[0]["id"] == str(REQUEST) and out[0]["requester_name"] == "Riya"
    assert conn.fetch.await_args.args[1:] == (AUTHOR, EVENT)
    assert "r.user_id = $1" in conn.fetch.await_args.args[0]


# ── the author answers ─────────────────────────────────────────────────────

def _open_request(**kw):
    row = {"id": REQUEST, "status": "open", "requester_id": READER, "review_id": REVIEW,
           "author_id": AUTHOR, "event_id": EVENT, "event_title": "Movie"}
    row.update(kw)
    return row


@pytest.mark.asyncio
async def test_author_answers_and_the_reader_is_notified():
    conn = _conn()
    conn.fetchrow.return_value = _open_request()

    out = await svc.respond(conn, REQUEST, {"id": AUTHOR, "name": "Asha"}, "resolved", "  Done, thanks  ")

    assert out == {"id": str(REQUEST), "status": "resolved", "reply": "Done, thanks"}
    update = [c for c in conn.execute.await_args_list if "UPDATE review_author_requests" in c.args[0]][0]
    assert update.args[1:] == (REQUEST, "resolved", "Done, thanks")
    user, event_name, payload = _notification(conn)
    assert user == str(READER)
    assert event_name == "review.author_request_reply"
    assert payload["status"] == "resolved" and payload["author_name"] == "Asha"


@pytest.mark.asyncio
async def test_declining_without_a_reply_is_fine():
    conn = _conn()
    conn.fetchrow.return_value = _open_request()
    out = await svc.respond(conn, REQUEST, {"id": AUTHOR}, "declined", None)
    assert out["status"] == "declined" and out["reply"] is None


@pytest.mark.asyncio
async def test_only_resolved_or_declined_are_valid_answers():
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.respond(_conn(), REQUEST, {"id": AUTHOR}, "open", None)
    assert err.value.status_code == 400


@pytest.mark.asyncio
async def test_too_long_reply_is_rejected():
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.respond(_conn(), REQUEST, {"id": AUTHOR}, "resolved", "x" * (svc.REPLY_MAX + 1))
    assert err.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("row", [None, _open_request(author_id=uuid.uuid4())])
async def test_someone_elses_or_missing_request_is_not_found(row):
    conn = _conn()
    conn.fetchrow.return_value = row
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.respond(conn, REQUEST, {"id": AUTHOR}, "resolved", None)
    assert err.value.status_code == 404
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_request_can_only_be_answered_once():
    conn = _conn()
    conn.fetchrow.return_value = _open_request(status="resolved")
    with pytest.raises(svc.AuthorRequestError) as err:
        await svc.respond(conn, REQUEST, {"id": AUTHOR}, "declined", None)
    assert err.value.status_code == 409
    conn.execute.assert_not_awaited()


# ── the HTTP layer ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_router_turns_service_errors_into_http_errors():
    conn = _conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as err:
        await router.send_request(REVIEW, router.AuthorRequestCreate(message="hi"),
                                  current_user={"id": READER}, conn=conn)
    assert err.value.status_code == 404

    with pytest.raises(HTTPException) as err:
        await router.answer_request(REQUEST, router.AuthorRequestAnswer(status="resolved"),
                                    current_user={"id": AUTHOR}, conn=conn)
    assert err.value.status_code == 404


@pytest.mark.asyncio
async def test_router_lists_requests_for_the_event():
    conn = _conn()
    conn.fetch.return_value = []
    assert await router.requests_about_my_review(EVENT, current_user={"id": AUTHOR}, conn=conn) == []


def test_request_bodies_are_validated():
    with pytest.raises(ValidationError):
        router.AuthorRequestCreate(message="")
    with pytest.raises(ValidationError):
        router.AuthorRequestCreate(message="x" * (svc.MESSAGE_MAX + 1))
    with pytest.raises(ValidationError):
        router.AuthorRequestAnswer(status="open")
    assert router.AuthorRequestAnswer(status="declined").reply is None


def test_routes_are_registered_in_the_app():
    from main import app

    paths = set(app.openapi()["paths"])
    assert "/api/review-requests/reviews/{review_id}" in paths
    assert "/api/review-requests/events/{event_id}" in paths
    assert "/api/review-requests/{request_id}" in paths
