"""Targeted unit tests covering audience & critic review endpoints, comments, moderation, and schemas."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from pydantic import ValidationError

import main
from database import get_conn
from dependencies import get_current_user
from routers.reviews import (
    count_words,
    delete_review,
    export_review,
    get_ai_review_summary,
    get_event_reviews,
    get_my_review,
    get_optional_user,
    is_approved_critic,
    list_review_reports,
    list_review_versions,
    post_comment,
    report_review,
    require_moderator,
    resolve_review_reports,
    revert_review_version,
    submit_review,
    toggle_pin_comment,
    toggle_upvote,
    update_review,
    validate_schedule,
)
from schemas.reviews import CommentCreate, CreateReviewRequest, UpdateReviewRequest


def _make_user(role: str = "customer", *, is_verified: bool = False, uid: uuid.UUID | None = None) -> dict:
    return {
        "id": uid or uuid.uuid4(),
        "name": f"User {role}",
        "email": f"{role}@ticketflow.test",
        "roles": [role] if role else [],
        "is_verified": is_verified,
        "publication": "Screen Daily" if role == "critic" else None,
        "avatar_url": "https://cdn.example/a.png",
        "bio": "Film critic" if role == "critic" else None,
    }


def _make_conn() -> AsyncMock:
    conn = AsyncMock()

    @asynccontextmanager
    async def _tx():
        yield

    conn.transaction = _tx
    return conn


def test_review_schema_validators_and_constraints():
    # CommentCreate strips whitespace and rejects empty/blank strings
    c = CommentCreate(content="  Nice point!  ")
    assert c.content == "Nice point!"
    with pytest.raises(ValidationError):
        CommentCreate(content="   \t\n  ")
    with pytest.raises(ValidationError):
        CommentCreate(content="")
    with pytest.raises(ValidationError):
        CommentCreate(content="x" * 1001)

    # CreateReviewRequest bounds on rating, headline, content
    eid = uuid.uuid4()
    valid = CreateReviewRequest(
        event_id=eid, rating=1.0, headline="abc", content="0123456789"
    )
    assert valid.is_spoiler is False
    assert valid.is_draft is False
    assert valid.sections is None and valid.media_url is None and valid.scheduled_for is None
    assert CreateReviewRequest(event_id=eid, rating=10.0, headline="h" * 255, content="0123456789").rating == 10.0
    assert CommentCreate(content="a").content == "a"
    assert len(CommentCreate(content="x" * 1000).content) == 1000

    for bad_rating in (0.9, 10.1):
        with pytest.raises(ValidationError):
            CreateReviewRequest(event_id=eid, rating=bad_rating, headline="Ok!", content="0123456789")
    for bad_hl in ("ab", "h" * 256):
        with pytest.raises(ValidationError):
            CreateReviewRequest(event_id=eid, rating=5.0, headline=bad_hl, content="0123456789")
    with pytest.raises(ValidationError):
        CreateReviewRequest(event_id=eid, rating=5.0, headline="abc", content="short9car")

    # UpdateReviewRequest partial validation bounds & rating scale normalization
    from schemas.reviews import normalize_rating

    upd = UpdateReviewRequest(rating=1.0, headline="abc", content="0123456789")
    assert upd.rating == 1.0
    assert UpdateReviewRequest(rating=10.0, headline="h" * 255).rating == 10.0
    for bad in [{"headline": "ab"}, {"headline": "x" * 256}, {"content": "short9car"}]:
        with pytest.raises(ValidationError):
            UpdateReviewRequest(**bad)
    for bad_rating in (0.9, 10.1):
        with pytest.raises(ValueError):
            normalize_rating("out_of_10", bad_rating)

    from schemas.reviews import CommentOut, CriticProfileOut, MovieAggregatesOut, ReviewAuthor, ReviewOut

    ra = ReviewAuthor(id="u1", name="A", email="a@b.c")
    assert ra.role == "customer" and ra.is_verified is False
    co = CommentOut(id="c1", review_id="r1", user_id="u1", content="hi", created_at=datetime.now(timezone.utc), author_name="A")
    assert co.is_pinned is False and co.is_critic is False and co.is_review_author is False
    ro = ReviewOut(
        id="r1", event_id=str(eid), user_id="u1", rating=6.0, headline="abc", content="0123456789",
        version=1, published_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc), author=ra,
    )
    assert ro.upvotes_count == 0 and ro.has_upvoted is False and ro.has_reported is False
    assert ro.is_verified_attendee is False and ro.comments_count == 0 and ro.comments == [] and ro.versions_count == 0
    agg = MovieAggregatesOut()
    assert agg.average_critic_score == 0.0 and agg.critic_fresh_percentage == 0 and agg.total_critic_reviews == 0
    assert agg.average_user_score == 0.0 and agg.user_fresh_percentage == 0 and agg.total_user_reviews == 0
    cp = CriticProfileOut(id="u1", name="Crit")
    assert cp.role == "critic" and cp.total_reviews == 0 and cp.average_rating == 0.0 and cp.fresh_percentage == 0
    assert cp.rating_history == {} and cp.reviews == []


def test_review_helper_functions_and_schedule_validation():
    assert is_approved_critic(None) is False
    assert is_approved_critic({"roles": []}) is False
    assert is_approved_critic({"roles": ["customer"]}) is False
    assert is_approved_critic({"roles": ["critic"]}) is True
    assert is_approved_critic({"roles": ["admin"]}) is True

    assert count_words("one two three") == 3
    assert count_words("one two", {"Story": "good plot", "Extra": 123}) == 4

    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    with pytest.raises(HTTPException) as exc1:
        validate_schedule(past)
    assert exc1.value.status_code == 400

    too_far = datetime.now(timezone.utc) + timedelta(days=366)
    with pytest.raises(HTTPException) as exc2:
        validate_schedule(too_far)
    assert exc2.value.status_code == 400

    naive_valid = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(tzinfo=None)
    validated = validate_schedule(naive_valid)
    assert validated.tzinfo == timezone.utc


@pytest.mark.asyncio
async def test_get_optional_user_branches():
    conn = _make_conn()
    assert await get_optional_user(auth=None, conn=conn) is None

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")
    with patch("routers.reviews.verify_firebase_token", return_value={"uid": "u1"}), patch(
        "routers.reviews.is_email_verified", return_value=False
    ):
        assert await get_optional_user(auth=creds, conn=conn) is None

    conn.fetchrow.return_value = {"id": uuid.uuid4(), "status": "blocked", "roles": ["customer"]}
    with patch("routers.reviews.verify_firebase_token", return_value={"uid": "u1"}), patch(
        "routers.reviews.is_email_verified", return_value=True
    ):
        assert await get_optional_user(auth=creds, conn=conn) is None

    uid = uuid.uuid4()
    conn.fetchrow.return_value = {"id": uid, "status": "active", "roles": ["critic"]}
    with patch("routers.reviews.verify_firebase_token", return_value={"uid": "u1"}), patch(
        "routers.reviews.is_email_verified", return_value=True
    ):
        u = await get_optional_user(auth=creds, conn=conn)
    assert u is not None and u["id"] == uid and u["roles"] == ["critic"]

    with patch("routers.reviews.verify_firebase_token", side_effect=RuntimeError("bad token")):
        assert await get_optional_user(auth=creds, conn=conn) is None


@pytest.mark.asyncio
async def test_get_event_reviews_aggregations_filters_and_comments():
    conn = _make_conn()
    eid = uuid.uuid4()
    rid1, rid2 = uuid.uuid4(), uuid.uuid4()
    u_crit, u_aud = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)

    # 404 when event does not exist
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await get_event_reviews(event_id=eid, critic_only=None, audience_only=None, sort_by="newest", current_user=None, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"id": eid, "title": "Dune"}
    # Aggregate rows: 2 critic (8.0 fresh, 4.0 rotten) => avg=6.0, fresh=50%; 1 audience (7.0) => avg=7.0, fresh=100%
    agg_rows = [
        {"rating": 8.0, "is_verified": True, "roles": ["critic"]},
        {"rating": 4.0, "is_verified": True, "roles": ["admin"]},
        {"rating": 7.0, "is_verified": False, "roles": ["customer"]},
    ]
    review_rows = [
        {
            "id": rid1,
            "event_id": eid,
            "user_id": u_crit,
            "rating": 8.0,
            "headline": "Epic visuals",
            "content": "Stunning cinema experience from start to finish.",
            "sections_json": '{"Visuals": "A+"}',
            "media_url": "https://img.example/1.jpg",
            "is_spoiler": True,
            "is_draft": False,
            "version": 2,
            "published_at": now,
            "updated_at": now,
            "author_name": "Crit",
            "author_email": "c@t.com",
            "author_verified": True,
            "author_publication": "Variety",
            "author_avatar": None,
            "author_bio": "Bio",
            "is_verified_attendee": True,
            "is_verified_pending": False,
            "watched_at": now,
            "watched_venue": "IMAX",
            "watched_city": "Ahmedabad",
            "author_roles": ["critic"],
            "upvotes_count": 5,
            "versions_count": 2,
        },
        {
            "id": rid2,
            "event_id": eid,
            "user_id": u_aud,
            "rating": 5.5,
            "headline": "Okay watch",
            "content": "Passable pacing overall.",
            "sections_json": "{bad json",
            "media_url": None,
            "is_spoiler": False,
            "is_draft": False,
            "version": 1,
            "published_at": now,
            "updated_at": now,
            "author_name": "Aud",
            "author_email": "a@t.com",
            "author_verified": False,
            "author_publication": None,
            "author_avatar": None,
            "author_bio": None,
            "is_verified_attendee": False,
            "is_verified_pending": False,
            "watched_at": None,
            "watched_venue": None,
            "watched_city": None,
            "author_roles": [],
            "upvotes_count": 1,
            "versions_count": 1,
        },
    ]
    comment_rows = [
        {
            "id": uuid.uuid4(),
            "review_id": rid1,
            "user_id": u_crit,
            "parent_comment_id": None,
            "content": "Thanks!",
            "is_pinned": True,
            "created_at": now,
            "author_name": "Crit",
            "author_avatar": None,
            "is_verified": True,
            "roles": ["critic"],
        }
    ]
    conn.fetch.side_effect = [
        agg_rows,
        review_rows,
        [{"review_id": rid1}],  # upvoted_set
        [{"review_id": rid2}],  # reported_set
        comment_rows,
    ]
    cur = _make_user("customer", uid=uuid.uuid4())
    resp = await get_event_reviews(
        event_id=eid, critic_only=True, audience_only=None, sort_by="highest", current_user=cur, conn=conn
    )
    assert resp.event_id == str(eid)
    assert resp.aggregates.total_critic_reviews == 2
    assert resp.aggregates.average_critic_score == 6.0
    assert resp.aggregates.critic_fresh_percentage == 50
    assert resp.aggregates.total_user_reviews == 1
    assert resp.aggregates.average_user_score == 7.0
    assert resp.aggregates.user_fresh_percentage == 100
    assert len(resp.reviews) == 2
    assert resp.reviews[0].has_upvoted is True
    assert resp.reviews[0].has_reported is False
    assert resp.reviews[0].sections == {"Visuals": "A+"}
    assert resp.reviews[0].comments_count == 1
    assert resp.reviews[0].comments[0].is_review_author is True
    assert resp.reviews[1].has_reported is True
    assert resp.reviews[1].sections is None


@pytest.mark.asyncio
async def test_get_my_review_and_ai_summary_branches():
    conn = _make_conn()
    eid = uuid.uuid4()
    user = _make_user("customer")
    now = datetime.now(timezone.utc)

    conn.fetchrow.return_value = None
    assert await get_my_review(event_id=eid, current_user=user, conn=conn) == {"review": None}

    rid = uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": rid,
        "rating": 9.0,
        "headline": "Amazing",
        "content": "Loved every minute!",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": True,
        "version": 1,
        "scheduled_for": now,
        "is_scheduled": False,
    }
    my = await get_my_review(event_id=eid, current_user=user, conn=conn)
    assert my["review"]["id"] == str(rid)
    assert my["review"]["rating"] == 9.0
    assert my["review"]["is_draft"] is True

    # AI summary 404 when event missing
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc:
        await get_ai_review_summary(event_id=eid, conn=conn)
    assert exc.value.status_code == 404

    # AI summary cache hit returns cached payload
    source_row = {"review_count": 2, "source_review_updated_at": now - timedelta(hours=1)}
    cached_row = {
        "review_count": 2,
        "source_review_updated_at": now - timedelta(hours=1),
        "generated_at": now - timedelta(hours=2),
        "audience_rating": 7.0,
        "critic_rating": 8.0,
        "overall_rating": 7.5,
        "audience_summary": "Audience loves music.",
        "critic_summary": "Critics praise cinematography.",
        "overall_summary": "Well received.",
        "audience_liked": ["Score"],
        "audience_disliked": [],
        "critic_liked": ["Acting"],
        "critic_disliked": ["Length"],
    }
    conn.fetchrow.side_effect = [{"id": eid, "title": "Movie"}, source_row, cached_row]
    cached_res = await get_ai_review_summary(event_id=eid, conn=conn)
    assert cached_res["cached"] is True
    assert cached_res["overall_rating"] == 7.5
    assert cached_res["audience_liked"] == ["Score"]

    # Cache miss regenerates via generate_summary, computes ratings, and handles errors (503 / 502)
    review_rows = [
        {"rating": 8.0, "headline": "H1", "content": "C1", "is_spoiler": False, "review_type": "critic"},
        {"rating": 6.0, "headline": "H2", "content": "C2", "is_spoiler": False, "review_type": "audience"},
    ]
    fake_ai = {
        "audience_summary": "Fresh audience summary",
        "critic_summary": "Fresh critic summary",
        "overall_summary": "Great",
        "audience_liked": ["Acting"],
        "audience_disliked": [],
        "critic_liked": ["Score"],
        "critic_disliked": [],
    }
    conn.fetchrow.side_effect = [{"id": eid, "title": "Movie"}, source_row, None]
    conn.fetch.side_effect = [review_rows]
    with patch("routers.reviews.generate_summary", new=AsyncMock(return_value=fake_ai)):
        fresh_res = await get_ai_review_summary(event_id=eid, conn=conn)
    assert fresh_res["cached"] is False
    assert fresh_res["critic_rating"] == 8.0
    assert fresh_res["audience_rating"] == 6.0
    assert fresh_res["overall_rating"] == 7.0

    conn.fetchrow.side_effect = [{"id": eid, "title": "Movie"}, source_row, None]
    conn.fetch.side_effect = [review_rows]
    with patch("routers.reviews.generate_summary", new=AsyncMock(side_effect=RuntimeError("no key"))):
        with pytest.raises(HTTPException) as exc_503:
            await get_ai_review_summary(event_id=eid, conn=conn)
    assert exc_503.value.status_code == 503

    conn.fetchrow.side_effect = [{"id": eid, "title": "Movie"}, source_row, None]
    conn.fetch.side_effect = [review_rows]
    with patch("routers.reviews.generate_summary", new=AsyncMock(side_effect=ValueError("bad json"))):
        with pytest.raises(HTTPException) as exc_502:
            await get_ai_review_summary(event_id=eid, conn=conn)
    assert exc_502.value.status_code == 502


@pytest.mark.asyncio
async def test_submit_update_delete_and_versioning_endpoints():
    conn = _make_conn()
    eid = uuid.uuid4()
    rid = uuid.uuid4()
    vid = uuid.uuid4()
    uid = uuid.uuid4()
    user = _make_user("customer", uid=uid)
    critic = _make_user("critic", uid=uid)
    now = datetime.now(timezone.utc)

    # submit_review duplicate conflict (409)
    conn.fetchrow.side_effect = [{"id": eid}, {"id": rid, "version": 1}]
    with pytest.raises(HTTPException) as exc:
        await submit_review(
            body=CreateReviewRequest(event_id=eid, rating=8.0, headline="Great!", content="0123456789abc"),
            current_user=user,
            conn=conn,
        )
    assert exc.value.status_code == 409

    # submit_review customer happy path
    inserted = {
        "id": rid,
        "event_id": eid,
        "user_id": uid,
        "rating": 8.0,
        "headline": "Great film",
        "content": "Enjoyed the soundtrack and pacing very much.",
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "scheduled_for": None,
        "version": 1,
        "published_at": now,
        "updated_at": now,
    }
    conn.fetchrow.side_effect = [{"id": eid}, None, inserted]
    out = await submit_review(
        body=CreateReviewRequest(
            event_id=eid,
            rating=8.0,
            headline="Great film",
            content="Enjoyed the soundtrack and pacing very much.",
        ),
        current_user=user,
        conn=conn,
    )
    assert out.id == str(rid) and out.versions_count == 1

    # submit_review UniqueViolationError -> 409
    conn.fetchrow.side_effect = [{"id": eid}, None, asyncpg.UniqueViolationError("dup")]
    with pytest.raises(HTTPException) as exc_uv:
        await submit_review(
            body=CreateReviewRequest(event_id=eid, rating=8.0, headline="Great", content="0123456789abc"),
            current_user=user,
            conn=conn,
        )
    assert exc_uv.value.status_code == 409

    # submit_review critic scheduling draft -> 400; invalid media_url -> 400
    conn.fetchrow.side_effect = [{"id": eid}]
    with pytest.raises(HTTPException) as exc_sched:
        await submit_review(
            body=CreateReviewRequest(
                event_id=eid,
                rating=8.0,
                headline="Critique",
                content="One two three four five six seven eight nine ten eleven",
                is_draft=True,
                scheduled_for=now + timedelta(hours=2),
            ),
            current_user=critic,
            conn=conn,
        )
    assert exc_sched.value.status_code == 400

    conn.fetchrow.side_effect = [{"id": eid}]
    with pytest.raises(HTTPException) as exc_url:
        await submit_review(
            body=CreateReviewRequest(
                event_id=eid,
                rating=8.0,
                headline="Critique",
                content="One two three four five six seven eight nine ten eleven",
                media_url="ftp://bad.url",
            ),
            current_user=critic,
            conn=conn,
        )
    assert exc_url.value.status_code == 400

    # update_review authorization, state errors, and version increment
    existing_rev = {
        "id": rid,
        "event_id": eid,
        "user_id": uid,
        "rating": 7.0,
        "headline": "Old headline",
        "content": "Old content with more than ten words for critic review.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "is_scheduled": False,
        "scheduled_for": None,
        "version": 1,
        "published_at": now,
        "updated_at": now,
    }
    other = _make_user("customer", uid=uuid.uuid4())
    conn.fetchrow.side_effect = [existing_rev]
    with pytest.raises(HTTPException) as exc_own:
        await update_review(review_id=rid, body=UpdateReviewRequest(headline="New title"), current_user=other, conn=conn)
    assert exc_own.value.status_code == 403

    # Published review cannot become draft
    conn.fetchrow.side_effect = [existing_rev]
    with pytest.raises(HTTPException) as exc_dr:
        await update_review(review_id=rid, body=UpdateReviewRequest(is_draft=True), current_user=user, conn=conn)
    assert exc_dr.value.status_code == 400

    # Updating a published review without scheduled_for increments version cleanly
    published_updated = dict(existing_rev, headline="Updated headline", version=2)
    conn.fetchrow.side_effect = [existing_rev, published_updated]
    pub_upd_out = await update_review(
        review_id=rid, body=UpdateReviewRequest(headline="Updated headline"), current_user=user, conn=conn
    )
    assert pub_upd_out.version == 2 and pub_upd_out.headline == "Updated headline"

    # Editing a draft with scheduled_for enters the elif branch where content_changed is defined
    draft_rev = dict(existing_rev, is_draft=True)
    future_time = now + timedelta(days=2)
    updated_rev = dict(draft_rev, headline="Updated headline", is_draft=False, scheduled_for=future_time, version=2)
    conn.fetchrow.side_effect = [draft_rev, updated_rev]
    upd_out = await update_review(
        review_id=rid,
        body=UpdateReviewRequest(headline="Updated headline", scheduled_for=future_time),
        current_user=critic,
        conn=conn,
    )
    assert upd_out.version == 2 and upd_out.headline == "Updated headline"

    # list_review_versions + revert_review_version
    conn.fetchrow.side_effect = [{"user_id": uid, "is_public": True}]
    conn.fetch.side_effect = [[{
        "id": vid, "review_id": rid, "version_number": 1, "rating": 7.0, "headline": "Old headline",
        "content": "Old body text", "sections_json": None, "is_spoiler": False, "change_summary": "Init", "created_at": now
    }]]
    vers = await list_review_versions(review_id=rid, current_user=None, conn=conn)
    assert len(vers) == 1 and vers[0].version_number == 1

    conn.fetchrow.side_effect = [existing_rev, {
        "id": vid, "version_number": 1, "rating": 7.0, "headline": "Old headline",
        "content": "Old body text", "sections_json": None, "is_spoiler": False
    }]
    rev_res = await revert_review_version(review_id=rid, version_id=vid, current_user=user, conn=conn)
    assert "Version 1" in rev_res["message"]

    # delete_review: unauthorized customer -> 403, manager on unreported -> 403, author -> deleted
    conn.fetchrow.side_effect = [existing_rev]
    with pytest.raises(HTTPException) as exc_del:
        await delete_review(review_id=rid, current_user=other, conn=conn)
    assert exc_del.value.status_code == 403

    mgr = _make_user("manager", uid=uuid.uuid4())
    conn.fetchrow.side_effect = [existing_rev]
    conn.fetchval.return_value = False
    with pytest.raises(HTTPException) as exc_mgr:
        await delete_review(review_id=rid, current_user=mgr, conn=conn)
    assert exc_mgr.value.status_code == 403

    conn.fetchrow.side_effect = [existing_rev]
    conn.fetch.side_effect = [[], []]
    conn.fetchval.return_value = 3
    del_out = await delete_review(review_id=rid, current_user=user, conn=conn)
    assert del_out == {"deleted": True}


@pytest.mark.asyncio
async def test_upvote_comments_pin_export_and_moderation():
    conn = _make_conn()
    rid = uuid.uuid4()
    cid = uuid.uuid4()
    pid = uuid.uuid4()
    uid = uuid.uuid4()
    user = _make_user("customer", uid=uid)
    mod = _make_user("manager", uid=uuid.uuid4())
    now = datetime.now(timezone.utc)

    # toggle_upvote add then remove
    conn.fetchval.side_effect = [True, 1, True, 0]
    conn.fetchrow.side_effect = [None, {"id": uuid.uuid4()}]
    assert await toggle_upvote(review_id=rid, current_user=user, conn=conn) == {"upvoted": True, "upvotes_count": 1}
    assert await toggle_upvote(review_id=rid, current_user=user, conn=conn) == {"upvoted": False, "upvotes_count": 0}

    # post_comment reply flattens nested reply parent -> original parent
    conn.fetchrow.side_effect = [
        {"id": rid, "user_id": uid, "is_public": True},
        {"id": cid, "review_id": rid, "parent_comment_id": pid},
        {"id": uuid.uuid4(), "content": "Reply", "is_pinned": False, "created_at": now},
    ]
    cmt = await post_comment(
        review_id=rid, body=CommentCreate(content="Reply", parent_comment_id=cid), current_user=user, conn=conn
    )
    assert cmt.parent_comment_id == str(pid) and cmt.is_review_author is True

    # toggle_pin_comment: cannot pin reply (400), cannot pin if not author (403), toggles top-level
    conn.fetchrow.side_effect = [{"id": cid, "review_author_id": uid, "parent_comment_id": pid, "is_pinned": False}]
    with pytest.raises(HTTPException) as exc_pin:
        await toggle_pin_comment(comment_id=cid, current_user=user, conn=conn)
    assert exc_pin.value.status_code == 400

    conn.fetchrow.side_effect = [{"id": cid, "review_author_id": uid, "parent_comment_id": None, "is_pinned": False}]
    pin_out = await toggle_pin_comment(comment_id=cid, current_user=user, conn=conn)
    assert pin_out == {"id": str(cid), "is_pinned": True}

    # export_review markdown & 404
    conn.fetchrow.side_effect = [None, {
        "event_title": "Interstellar",
        "author_name": "Critic",
        "publication": None,
        "published_at": now,
        "rating": 9.0,
        "headline": "Bold",
        "content": "Space odyssey",
    }]
    with pytest.raises(HTTPException) as exc_exp:
        await export_review(review_id=rid, format="txt", conn=conn)
    assert exc_exp.value.status_code == 404

    resp = await export_review(review_id=rid, format="markdown", conn=conn)
    assert resp.media_type == "text/markdown"
    assert b"Certified Fresh" in resp.body

    # report_review: self-report -> 400, duplicate -> 409, success -> {reported: True}
    from routers.reviews import ReportCreate, ReportResolve

    conn.fetchrow.side_effect = [{"user_id": uid, "is_public": True}]
    with pytest.raises(HTTPException) as exc_self:
        await report_review(review_id=rid, body=ReportCreate(reason="spam"), current_user=user, conn=conn)
    assert exc_self.value.status_code == 400

    conn.fetchrow.side_effect = [
        {"user_id": uuid.uuid4(), "is_public": True},
        {"user_id": uuid.uuid4(), "is_public": True},
    ]
    conn.execute.side_effect = [asyncpg.UniqueViolationError("dup"), "INSERT 0 1"]
    with pytest.raises(HTTPException) as exc_rep:
        await report_review(review_id=rid, body=ReportCreate(reason="spam", details="  bot "), current_user=user, conn=conn)
    assert exc_rep.value.status_code == 409
    assert await report_review(review_id=rid, body=ReportCreate(reason="spoiler"), current_user=user, conn=conn) == {"reported": True}

    # require_moderator + list_review_reports + resolve_review_reports
    with pytest.raises(HTTPException) as exc_mod:
        require_moderator(user)
    assert exc_mod.value.status_code == 403
    assert require_moderator(mod) == mod

    conn.fetch.side_effect = [[{
        "id": uuid.uuid4(),
        "review_id": rid,
        "reason": "spoiler",
        "details": "ending",
        "status": "open",
        "created_at": now,
        "reporter_name": "Reporter",
        "rating": 8.0,
        "headline": "H",
        "content": "C",
        "is_spoiler": False,
        "event_id": uuid.uuid4(),
        "event_title": "Movie",
        "author_name": "Author",
        "is_public": True,
    }]]
    rep_list = await list_review_reports(status_filter="open", moderator=mod, conn=conn)
    assert rep_list["items"][0]["open_count"] == 1

    conn.execute.side_effect = ["UPDATE 0", "UPDATE 2"]
    with pytest.raises(HTTPException) as exc_res:
        await resolve_review_reports(review_id=rid, body=ReportResolve(status="dismissed"), moderator=mod, conn=conn)
    assert exc_res.value.status_code == 404
    assert await resolve_review_reports(review_id=rid, body=ReportResolve(status="reviewed"), moderator=mod, conn=conn) == {
        "updated": 2,
        "status": "reviewed",
    }


def test_reviews_http_routing_wiring():
    conn = _make_conn()
    conn.fetchrow.return_value = None
    eid = uuid.uuid4()
    main.app.dependency_overrides[get_conn] = lambda: conn
    main.app.dependency_overrides[get_current_user] = lambda: _make_user("customer")
    try:
        client = TestClient(main.app)
        res = client.get(f"/api/reviews/events/{eid}/mine")
        assert res.status_code == 200 and res.json() == {"review": None}
    finally:
        main.app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_reviews_router_sort_filters_fresh_boundary_and_report_grouping():
    from routers.reviews import MAX_SCHEDULE_AHEAD, MIN_SCHEDULE_LEAD

    conn = _make_conn()
    eid = uuid.uuid4()
    rid1 = uuid.uuid4()
    now = datetime.now(timezone.utc)

    # Exact MIN_SCHEDULE_LEAD and MAX_SCHEDULE_AHEAD boundaries
    ok_min = validate_schedule(now + MIN_SCHEDULE_LEAD + timedelta(seconds=10))
    assert ok_min.tzinfo == timezone.utc
    with pytest.raises(HTTPException):
        validate_schedule(now + MIN_SCHEDULE_LEAD - timedelta(seconds=10))
    ok_max = validate_schedule(now + MAX_SCHEDULE_AHEAD - timedelta(seconds=10))
    assert ok_max.tzinfo == timezone.utc
    with pytest.raises(HTTPException):
        validate_schedule(now + MAX_SCHEDULE_AHEAD + timedelta(seconds=10))

    # Empty critics & boundary 6.0 fresh / 5.9 rotten for audience, sort modes & audience/critic filters
    for sort_by, crit_only, aud_only, sql_piece in [
        ("highest", True, None, "r.rating DESC"),
        ("lowest", None, True, "r.rating ASC"),
        ("helpful", None, None, "upvotes_count DESC"),
    ]:
        conn.fetchrow.return_value = {"id": eid, "title": "Dune"}
        conn.fetch.reset_mock()
        conn.fetch.side_effect = [
            [{"rating": 6.0, "is_verified": False, "roles": ["customer"]},
             {"rating": 5.9, "is_verified": False, "roles": ["customer"]}],
            [],
            [],
        ]
        res = await get_event_reviews(event_id=eid, critic_only=crit_only, audience_only=aud_only, sort_by=sort_by, current_user=None, conn=conn)
        assert res.aggregates.total_critic_reviews == 0
        assert res.aggregates.average_critic_score == 0.0
        assert res.aggregates.critic_fresh_percentage == 0
        assert res.aggregates.total_user_reviews == 2
        assert res.aggregates.average_user_score == 6.0
        assert res.aggregates.user_fresh_percentage == 50
        q_sql = conn.fetch.await_args_list[1].args[0]
        assert sql_piece in q_sql
        if crit_only:
            assert "(EXISTS (" in q_sql
        if aud_only:
            assert "(NOT EXISTS (" in q_sql

    # Critics-only rows -> tot_users == 0 path (avg=0.0, fresh=0) and critic_fresh 6.0 threshold
    conn.fetchrow.return_value = {"id": eid, "title": "Dune"}
    conn.fetch.side_effect = [
        [{"rating": 6.0, "is_verified": True, "roles": ["critic"]},
         {"rating": 5.9, "is_verified": True, "roles": ["critic"]}],
        [],
        [],
    ]
    res_c = await get_event_reviews(event_id=eid, critic_only=None, audience_only=None, sort_by="newest", current_user=None, conn=conn)
    assert res_c.aggregates.total_user_reviews == 0
    assert res_c.aggregates.average_user_score == 0.0
    assert res_c.aggregates.user_fresh_percentage == 0
    assert res_c.aggregates.total_critic_reviews == 2
    assert res_c.aggregates.average_critic_score == 6.0
    assert res_c.aggregates.critic_fresh_percentage == 50
    assert count_words("", {"Story": "   "}) == 0

    # list_review_reports with status_filter='all' groups multiple reports and counts only open ones
    mod = _make_user("admin")
    conn.fetch.side_effect = [[
        {
            "id": uuid.uuid4(), "review_id": rid1, "reason": "spam", "details": "d1",
            "status": "open", "created_at": now, "reporter_name": "R1",
            "rating": 7.0, "headline": "H", "content": "C", "is_spoiler": False,
            "event_id": eid, "event_title": "M", "author_name": "A", "is_public": False,
        },
        {
            "id": uuid.uuid4(), "review_id": rid1, "reason": "spoiler", "details": None,
            "status": "dismissed", "created_at": now - timedelta(hours=1), "reporter_name": "R2",
            "rating": 7.0, "headline": "H", "content": "C", "is_spoiler": False,
            "event_id": eid, "event_title": "M", "author_name": "A", "is_public": False,
        },
    ]]
    grouped = await list_review_reports(status_filter="all", moderator=mod, conn=conn)
    assert len(grouped["items"]) == 1
    assert grouped["items"][0]["open_count"] == 1
    assert len(grouped["items"][0]["reports"]) == 2
    assert "WHERE rr.status = 'open'" not in conn.fetch.await_args.args[0]
