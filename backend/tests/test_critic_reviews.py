import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, Mock
import pytest
from fastapi import HTTPException
from routers import reviews

reviews_module = reviews
from routers.reviews import (
    get_optional_user,
    require_moderator,
    list_review_reports,
    resolve_review_reports,
    get_critic_profile,
    update_review,
    toggle_pin_comment,
    export_review,
    submit_review,
    ReportCreate,
    ReportResolve,
    
    report_review,
)
from schemas.reviews import UpdateReviewRequest
from schemas.reviews import CreateReviewRequest
import asyncpg

def make_update_review_row(
    *,
    user_id="user-1",
    is_draft=True,
    scheduled_for=None,
    rating=8.0,
    headline="Original headline",
    content="Original review content",
    sections_json=None,
    media_url=None,
    is_spoiler=False,
    version=1,
):
    now = datetime.now(timezone.utc)

    return {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "user_id": user_id,
        "rating": rating,
        "headline": headline,
        "content": content,
        "sections_json": sections_json,
        "media_url": media_url,
        "is_spoiler": is_spoiler,
        "is_draft": is_draft,
        "scheduled_for": scheduled_for,
        "published_at": now,
        "updated_at": now,
        "version": version,
        "is_scheduled": (
            not is_draft
            and scheduled_for is not None
            and scheduled_for > now
        ),
    }


def make_updated_review_row(review, **changes):
    row = dict(review)
    row.update(changes)

    row["updated_at"] = datetime.now(timezone.utc)

    return row

def _user(role="customer", is_verified=False):
    return {
        "id": str(uuid.uuid4()),
        "name": f"Test {role.capitalize()}",
        "email": f"{role}@ticketflow.test",
        "roles": [role] if role else [],
        "is_verified": is_verified,
        "publication": "Daily Review" if role == "critic" else None,
        "avatar_url": None,
        "bio": "Movie lover" if role == "critic" else None,
    }


def _conn():
    conn = AsyncMock()
    @asynccontextmanager
    async def _tx():
        yield
    conn.transaction = _tx
    return conn


@pytest.mark.asyncio
async def test_regular_user_cannot_submit_review_sections():
    conn = _conn()
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}  # event exists
    user = _user("customer")
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating=8.0,
        headline="Great movie",
        content="This movie was really enjoyable and exciting to watch with family.",
        sections={"Story": "Engaging plot and twists."}
    )
    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(body=req, current_user=user, conn=conn)
    assert exc.value.status_code == 403
    assert "structured sections" in exc.value.detail


@pytest.mark.asyncio
async def test_regular_user_cannot_attach_media():
    conn = _conn()
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}
    user = _user("customer")
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating=8.0,
        headline="Great movie",
        content="This movie was really enjoyable and exciting to watch with family.",
        media_url="https://youtube.com/watch?v=123"
    )
    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(body=req, current_user=user, conn=conn)
    assert exc.value.status_code == 403
    assert "attach media" in exc.value.detail


@pytest.mark.asyncio
async def test_verified_customer_is_not_classified_as_critic():
    conn = _conn()
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}
    # User has is_verified=True (account phone/email verified), but role is customer
    user = _user("customer", is_verified=True)
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating=8.0,
        headline="Great movie",
        content="This movie was really enjoyable and exciting to watch with family.",
        sections={"Story": "Engaging plot and twists."}
    )
    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(body=req, current_user=user, conn=conn)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_critic_word_count_minimum_enforced():
    conn = _conn()
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}
    critic = _user("critic")
    # Only 5 words (< CRITIC_MIN_WORDS default 10)
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating=9.0,
        headline="Superb cinematic feat",
        content="Too short review for critic."
    )
    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(body=req, current_user=critic, conn=conn)
    assert exc.value.status_code == 400
    assert "at least 10 words" in exc.value.detail


@pytest.mark.asyncio
async def test_critic_word_count_maximum_enforced():
    conn = _conn()
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}
    critic = _user("critic")
    # > 1000 words
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating=9.0,
        headline="Superb cinematic feat",
        content="word " * 1050
    )
    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(body=req, current_user=critic, conn=conn)
    assert exc.value.status_code == 400
    assert "cannot exceed 1000 words" in exc.value.detail


@pytest.mark.asyncio
async def test_critic_review_creation_succeeds_with_sections_and_media():
    conn = _conn()
    event_id = uuid.uuid4()
    critic = _user("critic")
    rev_id = str(uuid.uuid4())

    # event lookup then existing check then insert
    conn.fetchrow.side_effect = [
        {"id": event_id},  # event check
        None,              # existing review check
        {                  # INSERT INTO reviews returning *
            "id": rev_id,
            "event_id": str(event_id),
            "user_id": critic["id"],
            "rating": 9.0,
            "headline": "A Masterpiece of Direction",
            "content": "An extraordinary cinema experience that completely revitalizes modern filmmaking with sheer ambition.",
            "sections_json": '{"Story": "Compelling narrative.", "Verdict": "Must watch."}',
            "media_url": "https://youtube.com/watch?v=sample-trailer",
            "is_spoiler": False,
            "is_draft": False,
            "scheduled_for": None,
            "version": 1,
            "published_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    ]

    req = CreateReviewRequest(
        event_id=event_id,
        rating=9.0,
        headline="A Masterpiece of Direction",
        content="An extraordinary cinema experience that completely revitalizes modern filmmaking with sheer ambition.",
        sections={"Story": "Compelling narrative.", "Verdict": "Must watch."},
        media_url="https://youtube.com/watch?v=sample-trailer"
    )

    res = await reviews.submit_review(body=req, current_user=critic, conn=conn)
    assert res.id == rev_id
    assert res.author.role == "critic"
    assert res.media_url == "https://youtube.com/watch?v=sample-trailer"


@pytest.mark.asyncio
async def test_public_critic_profile_success():
    conn = _conn()
    critic_id = uuid.uuid4()
    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": critic_id,
        "name": "Jane Critic",
        "email": "jane@variety.com",
        "publication": "Variety Weekly",
        "avatar_url": "https://example.com/avatar.jpg",
        "bio": "Film critic with 15 years experience.",
        "roles": ["critic"]
    }

    conn.fetch.return_value = [
        {
            "id": uuid.uuid4(),
            "event_id": event_id,
            "event_title": "Interstellar",
            "event_poster": "https://example.com/poster.jpg",
            "event_genre": "Sci-Fi",
            "rating": 9.5,
            "headline": "Breathtaking Space Odyssey",
            "content": "A wondrous trip across the cosmos.",
            "sections_json": '{"Direction": "Christopher Nolan at his peak"}',
            "media_url": "https://youtube.com/watch?v=interstellar",
            "is_spoiler": False,
            "version": 1,
            "published_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
            "upvotes_count": 42
        }
    ]

    profile = await get_critic_profile(critic_id=critic_id, conn=conn)
    assert profile.name == "Jane Critic"
    assert profile.publication == "Variety Weekly"
    assert profile.total_reviews == 1
    assert profile.average_rating == 9.5
    assert profile.fresh_percentage == 100
    assert len(profile.reviews) == 1
    assert profile.reviews[0]["event_title"] == "Interstellar"


@pytest.mark.asyncio
async def test_public_critic_profile_404_for_non_critic():
    conn = _conn()
    user_id = uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": user_id,
        "name": "John Customer",
        "email": "john@example.com",
        "publication": None,
        "avatar_url": None,
        "bio": None,
        "roles": ["customer"]
    }
    with pytest.raises(HTTPException) as exc:
        await get_critic_profile(critic_id=user_id, conn=conn)
    assert exc.value.status_code == 404
    assert "not an approved critic" in exc.value.detail

@pytest.mark.asyncio
async def test_get_event_reviews_rejects_missing_event():
    """S2-F01-WB-01: Missing event returns 404."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    event_id = uuid.uuid4()

    with pytest.raises(HTTPException) as exc_info:
        await reviews.get_event_reviews(
            event_id=event_id,
            current_user=None,
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Event not found"

@pytest.mark.asyncio
async def test_get_event_reviews_calculates_separate_critic_and_audience_scores():
    """S2-F01-WB-02: Critic and audience scores are aggregated separately."""
    conn = AsyncMock()

    event_id = uuid.uuid4()
    review_id_critic = uuid.uuid4()
    review_id_user = uuid.uuid4()
    user_id_critic = uuid.uuid4()
    user_id_user = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Test Event",
    }

    conn.fetch.side_effect = [
        # 1. Aggregation rows
        [
            {
                "rating": 8.0,
                "is_verified": True,
                "roles": ["critic"],
            },
            {
                "rating": 6.0,
                "is_verified": False,
                "roles": [],
            },
        ],

        # 2. Actual review rows
        [
            {
                "id": review_id_critic,
                "event_id": event_id,
                "user_id": user_id_critic,
                "rating": 8.0,
                "headline": "Excellent",
                "content": "A very good event.",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": False,
                "version": 1,
                "published_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
                "author_name": "Critic",
                "author_email": "critic@example.com",
                "author_verified": True,
                "author_publication": "Film Daily",
                "author_avatar": None,
                "author_bio": "Film critic",
                "is_verified_attendee": True,
                "author_roles": ["critic"],
                "upvotes_count": 3,
                "versions_count": 1,
                "watched_at": None,
                "watched_venue": None,
                "watched_city": None,
            },
            {
                "id": review_id_user,
                "event_id": event_id,
                "user_id": user_id_user,
                "rating": 6.0,
                "headline": "Good",
                "content": "I enjoyed this event.",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": False,
                "version": 1,
                "published_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
                "author_name": "Customer",
                "author_email": "user@example.com",
                "author_verified": False,
                "author_publication": None,
                "author_avatar": None,
                "author_bio": None,
                "is_verified_attendee": True,
                "author_roles": [],
                "upvotes_count": 1,
                "versions_count": 1,
                "watched_at": None,
                "watched_venue": None,
                "watched_city": None,
            },
        ],

        # 3. Comments
        [],
    ]

    result = await reviews.get_event_reviews(
        event_id=event_id,
        current_user=None,
        conn=conn,
    )

    assert result.aggregates.average_critic_score == 8.0
    assert result.aggregates.total_critic_reviews == 1
    assert result.aggregates.critic_fresh_percentage == 100

    assert result.aggregates.average_user_score == 6.0
    assert result.aggregates.total_user_reviews == 1
    assert result.aggregates.user_fresh_percentage == 100

    assert len(result.reviews) == 2
@pytest.mark.asyncio
async def test_get_event_reviews_handles_no_reviews():
    """S2-F01-WB-03: Empty review set produces zero aggregates."""
    conn = AsyncMock()

    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Empty Event",
    }

    conn.fetch.return_value = []

    result = await reviews.get_event_reviews(
        event_id=event_id,
        current_user=None,
        conn=conn,
    )

    assert result.aggregates.average_critic_score == 0.0
    assert result.aggregates.critic_fresh_percentage == 0
    assert result.aggregates.total_critic_reviews == 0

    assert result.aggregates.average_user_score == 0.0
    assert result.aggregates.user_fresh_percentage == 0
    assert result.aggregates.total_user_reviews == 0

    assert result.reviews == []

@pytest.mark.asyncio
async def test_get_event_reviews_supports_critic_only_filter():
    """S2-F01-WB-04: critic_only adds the critic filter."""
    conn = AsyncMock()

    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Critic Event",
    }

    conn.fetch.side_effect = [
        [],
        [],
    ]

    result = await reviews.get_event_reviews(
        event_id=event_id,
        critic_only=True,
        current_user=None,
        conn=conn,
    )

    assert result.event_id == str(event_id)

    # The second fetch is the review query.
    review_query = conn.fetch.await_args_list[1].args[0]

    assert "rc.code IN ('critic', 'admin')" in review_query

@pytest.mark.asyncio
async def test_get_event_reviews_supports_audience_only_filter():
    """S2-F01-WB-05: audience_only adds the audience filter."""
    conn = AsyncMock()

    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Audience Event",
    }

    conn.fetch.side_effect = [
        [],
        [],
    ]

    result = await reviews.get_event_reviews(
        event_id=event_id,
        audience_only=True,
        current_user=None,
        conn=conn,
    )

    assert result.event_id == str(event_id)

    review_query = conn.fetch.await_args_list[1].args[0]

    assert "ra.code IN ('critic', 'admin')" in review_query

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("sort_by", "expected_sql"),
    [
        ("highest", "r.rating DESC, r.published_at DESC"),
        ("lowest", "r.rating ASC, r.published_at DESC"),
        ("helpful", "upvotes_count DESC, r.published_at DESC"),
    ],
)
async def test_get_event_reviews_supports_sorting(
    sort_by,
    expected_sql,
):
    """S2-F01-WB-06: Review sorting options generate the correct ORDER BY."""
    conn = AsyncMock()

    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Sorted Event",
    }

    conn.fetch.side_effect = [
        [],
        [],
    ]

    await reviews.get_event_reviews(
        event_id=event_id,
        sort_by=sort_by,
        current_user=None,
        conn=conn,
    )

    review_query = conn.fetch.await_args_list[1].args[0]

    assert f"ORDER BY {expected_sql}" in review_query

@pytest.mark.asyncio
async def test_get_event_reviews_loads_current_user_upvotes_and_reports():
    """S2-F01-WB-07: Authenticated users receive upvote/report state."""
    conn = AsyncMock()

    event_id = uuid.uuid4()
    review_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Review Event",
    }

    review_row = {
        "id": review_id,
        "event_id": event_id,
        "user_id": uuid.uuid4(),
        "rating": 8.0,
        "headline": "Great",
        "content": "A great event.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "version": 1,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "author_name": "Reviewer",
        "author_email": "reviewer@example.com",
        "author_verified": True,
        "author_publication": "Daily",
        "author_avatar": None,
        "author_bio": None,
        "is_verified_attendee": True,
        "author_roles": ["critic"],
        "upvotes_count": 4,
        "versions_count": 2,
        "watched_at": None,
        "watched_venue": None,
        "watched_city": None,
    }

    conn.fetch.side_effect = [
        # 1. Aggregates
        [
            {
                "rating": 8.0,
                "is_verified": True,
                "roles": ["critic"],
            }
        ],

        # 2. Reviews
        [review_row],

        # 3. Current user's upvotes
        [{"review_id": review_id}],

        # 4. Current user's reports
        [{"review_id": review_id}],

        # 5. Comments
        [],
    ]

    result = await reviews.get_event_reviews(
        event_id=event_id,
        current_user={"id": user_id},
        conn=conn,
    )

    assert len(result.reviews) == 1

    review = result.reviews[0]

    assert review.id == str(review_id)
    assert review.has_upvoted is True
    assert review.has_reported is True
    assert review.upvotes_count == 4
@pytest.mark.asyncio
async def test_get_event_reviews_parses_sections_and_handles_invalid_json():
    """S2-F01-WB-08: Review sections are parsed safely."""
    conn = AsyncMock()

    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
        "title": "Sections Event",
    }

    base = {
        "event_id": event_id,
        "user_id": uuid.uuid4(),
        "rating": 7.0,
        "headline": "Review",
        "content": "This is a sufficiently long review.",
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "version": 1,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "author_name": "Reviewer",
        "author_email": "reviewer@example.com",
        "author_verified": False,
        "author_publication": None,
        "author_avatar": None,
        "author_bio": None,
        "is_verified_attendee": False,
        "author_roles": [],
        "upvotes_count": 0,
        "versions_count": 1,
        "watched_at": None,
        "watched_venue": None,
        "watched_city": None,
    }

    valid_review = {
        **base,
        "id": uuid.uuid4(),
        "sections_json": '{"Story": "Strong", "Direction": "Good"}',
    }

    invalid_review = {
        **base,
        "id": uuid.uuid4(),
        "sections_json": "{invalid-json",
    }

    conn.fetch.side_effect = [
        # 1. Aggregates
        [
            {
                "rating": 7.0,
                "is_verified": False,
                "roles": [],
            }
        ],

        # 2. Reviews
        [valid_review, invalid_review],

        # 3. Comments
        [],
    ]

    result = await reviews.get_event_reviews(
        event_id=event_id,
        current_user=None,
        conn=conn,
    )

    assert len(result.reviews) == 2

    valid_result = next(
        r for r in result.reviews
        if r.id == str(valid_review["id"])
    )

    invalid_result = next(
        r for r in result.reviews
        if r.id == str(invalid_review["id"])
    )

    assert valid_result.sections == {
        "Story": "Strong",
        "Direction": "Good",
    }

    assert invalid_result.sections is None

@pytest.mark.asyncio
async def test_validate_schedule_accepts_valid_future_datetime():
    """S2-F01-WB-09: Valid future schedule is accepted and normalized to UTC."""
    when = datetime.now(timezone.utc) + timedelta(minutes=5)

    result = reviews.validate_schedule(when)

    assert result == when
    assert result.tzinfo == timezone.utc


@pytest.mark.asyncio
async def test_validate_schedule_converts_naive_datetime_to_utc():
    """S2-F01-WB-10: Naive schedule datetime is treated as UTC."""
    when = datetime.now() + timedelta(minutes=5)

    result = reviews.validate_schedule(when)

    assert result.tzinfo == timezone.utc
    assert result.replace(tzinfo=None) == when


@pytest.mark.asyncio
async def test_validate_schedule_rejects_time_too_soon():
    """S2-F01-WB-11: Scheduling less than one minute ahead is rejected."""
    when = datetime.now(timezone.utc) + timedelta(seconds=10)

    with pytest.raises(HTTPException) as exc:
        reviews.validate_schedule(when)

    assert exc.value.status_code == 400
    assert "at least 1 minute" in exc.value.detail


@pytest.mark.asyncio
async def test_validate_schedule_rejects_time_more_than_one_year_ahead():
    """S2-F01-WB-12: Scheduling more than one year ahead is rejected."""
    when = datetime.now(timezone.utc) + timedelta(days=366)

    with pytest.raises(HTTPException) as exc:
        reviews.validate_schedule(when)

    assert exc.value.status_code == 400
    assert "at most 1 year ahead" in exc.value.detail


@pytest.mark.asyncio
async def test_get_my_review_returns_none_when_user_has_not_reviewed():
    """S2-F01-WB-13: User with no review receives a null review."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    event_id = uuid.uuid4()
    user_id = uuid.uuid4()

    result = await reviews.get_my_review(
        event_id=event_id,
        current_user={"id": user_id},
        conn=conn,
    )

    assert result == {"review": None}
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_my_review_returns_existing_review():
    """S2-F01-WB-14: Existing user review is serialized correctly."""
    conn = AsyncMock()

    review_id = uuid.uuid4()
    event_id = uuid.uuid4()
    scheduled_for = datetime.now(timezone.utc) + timedelta(hours=2)

    conn.fetchrow.return_value = {
        "id": review_id,
        "rating": 8.5,
        "headline": "Excellent Event",
        "content": "This was a very enjoyable event.",
        "is_spoiler": True,
        "is_draft": False,
        "version": 2,
        "scheduled_for": scheduled_for,
        "is_scheduled": True,
    }

    result = await reviews.get_my_review(
        event_id=event_id,
        current_user={"id": uuid.uuid4()},
        conn=conn,
    )

    review = result["review"]

    assert review["id"] == str(review_id)
    assert review["rating"] == 8.5
    assert review["headline"] == "Excellent Event"
    assert review["content"] == "This was a very enjoyable event."
    assert review["is_spoiler"] is True
    assert review["is_draft"] is False
    assert review["version"] == 2
    assert review["scheduled_for"] == scheduled_for.isoformat()
    assert review["is_scheduled"] is True


@pytest.mark.asyncio
async def test_submit_review_rejects_missing_event():
    """S2-F01-WB-15: Review submission rejects an unknown event."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    event_id = uuid.uuid4()
    user_id = uuid.uuid4()

    body = reviews.CreateReviewRequest(
        event_id=event_id,
        rating=8.0,
        headline="Great Event",
        content="This was a very enjoyable event.",
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(
            body=body,
            current_user={
                "id": user_id,
                "name": "Test User",
                "email": "test@example.com",
                "roles": [],
                "is_verified": False,
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Event not found"


@pytest.mark.asyncio
async def test_submit_review_rejects_scheduled_draft():
    """S2-F01-WB-16: Draft reviews cannot be scheduled."""
    conn = AsyncMock()

    event_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": event_id,
    }

    body = reviews.CreateReviewRequest(
        event_id=event_id,
        rating=8.0,
        headline="Scheduled Draft",
        content="This review should not be scheduled as a draft because scheduling drafts is invalid.",
        is_draft=True,
        scheduled_for=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(
            body=body,
            current_user={
                "id": uuid.uuid4(),
                "name": "Test Critic",
                "email": "critic@example.com",
                "roles": ["critic"],
                "is_verified": True,
                "is_approved_critic": True,
                "publication": "Test Publication",
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "A draft cannot be scheduled"

@pytest.mark.asyncio
async def test_submit_review_rejects_duplicate_review():
    """S2-F01-WB-17: A user cannot submit a second review for the same event."""
    conn = AsyncMock()

    event_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {"id": event_id},
        {"id": uuid.uuid4(), "version": 1},
    ]

    body = reviews.CreateReviewRequest(
        event_id=event_id,
        rating=8.0,
        headline="Already Reviewed",
        content="This event has already been reviewed.",
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.submit_review(
            body=body,
            current_user={
                "id": user_id,
                "name": "Test User",
                "email": "test@example.com",
                "roles": [],
                "is_verified": False,
            },
            conn=conn,
        )

    assert exc.value.status_code == 409
    assert "already reviewed" in exc.value.detail

def make_review_row(
    *,
    review_id=None,
    event_id=None,
    user_id=None,
    is_draft=False,
    is_scheduled=False,
    scheduled_for=None,
    version=1,
):
    return {
        "id": review_id or uuid.uuid4(),
        "event_id": event_id or uuid.uuid4(),
        "user_id": user_id or uuid.uuid4(),
        "rating": 8.0,
        "headline": "Original Headline",
        "content": "This is the original review content with more than enough words for critic validation.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": is_draft,
        "is_scheduled": is_scheduled,
        "scheduled_for": scheduled_for,
        "published_at": None if is_draft else datetime.now(timezone.utc),
        "version": version,
    }

@pytest.mark.asyncio
async def test_update_review_rejects_missing_review():
    """S2-F01-WB-18: Updating a nonexistent review returns 404."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    body = reviews.UpdateReviewRequest(
        headline="Updated Headline",
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=uuid.uuid4(),
            body=body,
            current_user={"id": uuid.uuid4(), "roles": []},
            conn=conn,
        )

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_update_review_rejects_unauthorized_user():
    """S2-F01-WB-19: Only the owner or admin can update a review."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()

    conn.fetchrow.return_value = make_review_row(
        user_id=owner_id,
        is_draft=True,
    )

    body = reviews.UpdateReviewRequest(
        headline="Unauthorized Update",
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=uuid.uuid4(),
            body=body,
            current_user={
                "id": uuid.uuid4(),
                "roles": [],
            },
            conn=conn,
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_update_review_rejects_published_review_becoming_draft():
    """S2-F01-WB-20: Published reviews cannot be changed back to drafts."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()

    conn.fetchrow.return_value = make_review_row(
        user_id=owner_id,
        is_draft=False,
        is_scheduled=False,
    )

    body = reviews.UpdateReviewRequest(
        is_draft=True,
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=uuid.uuid4(),
            body=body,
            current_user={
                "id": owner_id,
                "roles": [],
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert "published review" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_update_review_rejects_already_published_review():
    """S2-F01-WB-21: Publishing an already published review is rejected."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()

    conn.fetchrow.return_value = make_review_row(
        user_id=owner_id,
        is_draft=False,
        is_scheduled=False,
    )

    body = reviews.UpdateReviewRequest(
        publish_now=True,
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=uuid.uuid4(),
            body=body,
            current_user={
                "id": owner_id,
                "roles": [],
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert "already published" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_update_review_rejects_scheduling_published_review():
    """S2-F01-WB-22: A published review cannot be scheduled."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()

    conn.fetchrow.return_value = make_review_row(
        user_id=owner_id,
        is_draft=False,
        is_scheduled=False,
    )

    body = reviews.UpdateReviewRequest(
        scheduled_for=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=uuid.uuid4(),
            body=body,
            current_user={
                "id": owner_id,
                "roles": ["critic"],
                "is_verified": True,
                "is_approved_critic": True,
                "publication": "Test Publication",
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert "draft or scheduled" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_update_review_rejects_draft_with_schedule():
    """S2-F01-WB-23: A review cannot simultaneously be draft and scheduled."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()

    conn.fetchrow.return_value = make_review_row(
        user_id=owner_id,
        is_draft=True,
        is_scheduled=False,
    )

    body = reviews.UpdateReviewRequest(
        is_draft=True,
        scheduled_for=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=uuid.uuid4(),
            body=body,
            current_user={
                "id": owner_id,
                "roles": ["critic"],
                "is_verified": True,
                "is_approved_critic": True,
                "publication": "Test Publication",
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "A draft cannot be scheduled"

@pytest.mark.asyncio
async def test_update_review_draft_can_be_published():
    """S2-F01-WB-24: A draft review can be published immediately."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()
    review_id = uuid.uuid4()
    event_id = uuid.uuid4()

    old_row = make_review_row(
        review_id=review_id,
        event_id=event_id,
        user_id=owner_id,
        is_draft=True,
    )

    updated_row = {
    **old_row,
    "headline": "Updated Headline",
    "is_draft": False,
    "is_scheduled": False,
    "scheduled_for": None,
    "published_at": datetime.now(timezone.utc),
    "updated_at": datetime.now(timezone.utc),
    "version": old_row["version"] + 1,
}

    conn.fetchrow.side_effect = [
        old_row,
        updated_row,
    ]

    body = reviews.UpdateReviewRequest(
        headline="Updated Headline",
        publish_now=True,
    )

    result = await reviews.update_review(
        review_id=review_id,
        body=body,
        current_user={
            "id": owner_id,
            "name": "Test User",
            "email": "test@example.com",
            "roles": [],
            "is_verified": False,
        },
        conn=conn,
    )

    assert result.headline == "Updated Headline"
    assert result.is_draft is False
    assert result.scheduled_for is None
    assert result.version == old_row["version"] + 1
    assert result.published_at is not None
    assert result.updated_at is not None

@pytest.mark.asyncio
async def test_update_review_draft_can_be_scheduled():
    """S2-F01-WB-25: A draft review can be scheduled for future publishing."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()
    review_id = uuid.uuid4()

    old_row = make_review_row(
        review_id=review_id,
        user_id=owner_id,
        is_draft=True,
    )

    scheduled_for = datetime.now(timezone.utc) + timedelta(hours=2)

    updated_row = {
        **old_row,
        "is_draft": False,
        "is_scheduled": True,
        "scheduled_for": scheduled_for,
        "published_at": scheduled_for,
        "updated_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.side_effect = [
        old_row,
        updated_row,
    ]

    body = reviews.UpdateReviewRequest(
        scheduled_for=scheduled_for,
    )

    result = await reviews.update_review(
        review_id=review_id,
        body=body,
        current_user={
            "id": owner_id,
            "name": "Test Critic",
            "email": "critic@example.com",
            "roles": ["critic"],
            "is_verified": True,
            "is_approved_critic": True,
            "publication": "Test Publication",
        },
        conn=conn,
    )

    assert result.is_draft is False
    assert result.scheduled_for == scheduled_for
    assert result.published_at == scheduled_for
    assert result.updated_at is not None

@pytest.mark.asyncio
async def test_update_review_scheduled_review_can_be_rescheduled():
    """S2-F01-WB-26: A scheduled review can be given a new schedule."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()
    review_id = uuid.uuid4()

    old_schedule = datetime.now(timezone.utc) + timedelta(hours=1)
    new_schedule = datetime.now(timezone.utc) + timedelta(hours=3)

    old_row = make_review_row(
        review_id=review_id,
        user_id=owner_id,
        is_draft=False,
        is_scheduled=True,
        scheduled_for=old_schedule,
    )

    updated_row = {
        **old_row,
        "scheduled_for": new_schedule,
        "is_scheduled": True,
        "published_at": new_schedule,
        "updated_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.side_effect = [
        old_row,
        updated_row,
    ]

    body = reviews.UpdateReviewRequest(
        scheduled_for=new_schedule,
    )

    result = await reviews.update_review(
        review_id=review_id,
        body=body,
        current_user={
            "id": owner_id,
            "name": "Test Critic",
            "email": "critic@example.com",
            "roles": ["critic"],
            "is_verified": True,
            "is_approved_critic": True,
            "publication": "Test Publication",
        },
        conn=conn,
    )

    assert result.scheduled_for == new_schedule
    assert result.is_draft is False
    assert result.published_at == new_schedule
    assert result.updated_at is not None

@pytest.mark.asyncio
async def test_update_review_scheduled_review_can_be_published():
    """S2-F01-WB-27: A scheduled review can be published immediately."""
    conn = AsyncMock()

    owner_id = uuid.uuid4()
    review_id = uuid.uuid4()

    old_row = make_review_row(
        review_id=review_id,
        user_id=owner_id,
        is_draft=False,
        is_scheduled=True,
        scheduled_for=datetime.now(timezone.utc) + timedelta(hours=2),
    )

    updated_row = {
        **old_row,
        "is_scheduled": False,
        "scheduled_for": None,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.side_effect = [
        old_row,
        updated_row,
    ]

    body = reviews.UpdateReviewRequest(
        publish_now=True,
    )

    result = await reviews.update_review(
        review_id=review_id,
        body=body,
        current_user={
            "id": owner_id,
            "name": "Test Critic",
            "email": "critic@example.com",
            "roles": ["critic"],
            "is_verified": True,
            "is_approved_critic": True,
            "publication": "Test Publication",
        },
        conn=conn,
    )

    assert result.is_draft is False
    assert result.scheduled_for is None
    assert result.published_at is not None
    assert result.updated_at is not None

@pytest.mark.asyncio
async def test_get_ai_review_summary_event_not_found():
    """S2-F01-WB: AI summary returns 404 when the event does not exist."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await reviews.get_ai_review_summary(
            event_id=event_id,
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Event not found"

@pytest.mark.asyncio
async def test_get_ai_review_summary_returns_valid_cached_summary(monkeypatch):
    """S2-F01-WB: A valid cache is returned without regenerating AI summary."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    generated_at = datetime.now(timezone.utc) - timedelta(days=1)
    source_updated_at = datetime.now(timezone.utc) - timedelta(hours=2)

    event_row = {
        "id": event_id,
        "title": "Test Event",
    }

    source_row = {
        "review_count": 2,
        "source_review_updated_at": source_updated_at,
    }

    cache_row = {
        "event_id": event_id,
        "generated_at": generated_at,
        "review_count": 2,
        "source_review_updated_at": source_updated_at,
        "audience_rating": 8.0,
        "critic_rating": 9.0,
        "overall_rating": 8.5,
        "audience_summary": "Audience liked it.",
        "critic_summary": "Critics praised it.",
        "overall_summary": "Overall positive.",
        "audience_liked": ["Acting"],
        "audience_disliked": ["Length"],
        "critic_liked": ["Direction"],
        "critic_disliked": ["Pacing"],
    }

    conn.fetchrow.side_effect = [
        event_row,
        source_row,
        cache_row,
    ]

    monkeypatch.setenv("AI_REVIEW_CACHE_DAYS", "7")

    generate_mock = AsyncMock()
    monkeypatch.setattr(reviews, "generate_summary", generate_mock)

    result = await reviews.get_ai_review_summary(
        event_id=event_id,
        conn=conn,
    )

    assert result["cached"] is True
    assert result["event_id"] == str(event_id)
    assert result["review_count"] == 2
    assert result["audience_rating"] == 8.0
    assert result["critic_rating"] == 9.0
    assert result["overall_rating"] == 8.5
    assert result["audience_liked"] == ["Acting"]
    assert result["audience_disliked"] == ["Length"]
    assert result["critic_liked"] == ["Direction"]
    assert result["critic_disliked"] == ["Pacing"]

    generate_mock.assert_not_awaited()
    conn.fetch.assert_not_awaited()
    conn.execute.assert_not_awaited()

@pytest.mark.asyncio
async def test_get_ai_review_summary_regenerates_expired_cache(monkeypatch):
    """S2-F01-WB: Expired cache causes AI summary regeneration."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    source_updated_at = datetime.now(timezone.utc) - timedelta(days=10)

    event_row = {
        "id": event_id,
        "title": "Test Event",
    }

    source_row = {
        "review_count": 2,
        "source_review_updated_at": source_updated_at,
    }

    cache_row = {
        "event_id": event_id,
        "generated_at": datetime.now(timezone.utc) - timedelta(days=10),
        "review_count": 2,
        "source_review_updated_at": source_updated_at,
        "audience_rating": 7.0,
        "critic_rating": 8.0,
        "overall_rating": 7.5,
        "audience_summary": "Old audience summary",
        "critic_summary": "Old critic summary",
        "overall_summary": "Old overall summary",
        "audience_liked": [],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }

    review_rows = [
        {
            "rating": 8.0,
            "headline": "Great",
            "content": "Audience review",
            "is_spoiler": False,
            "review_type": "audience",
        },
        {
            "rating": 9.0,
            "headline": "Excellent",
            "content": "Critic review",
            "is_spoiler": False,
            "review_type": "critic",
        },
    ]

    conn.fetchrow.side_effect = [
        event_row,
        source_row,
        cache_row,
    ]
    conn.fetch.return_value = review_rows

    ai_result = {
        "audience_summary": "New audience summary",
        "critic_summary": "New critic summary",
        "overall_summary": "New overall summary",
        "audience_liked": ["Acting"],
        "audience_disliked": [],
        "critic_liked": ["Direction"],
        "critic_disliked": ["Pacing"],
    }

    monkeypatch.setenv("AI_REVIEW_CACHE_DAYS", "7")
    monkeypatch.setattr(
        reviews,
        "generate_summary",
        AsyncMock(return_value=ai_result),
    )

    result = await reviews.get_ai_review_summary(
        event_id=event_id,
        conn=conn,
    )

    assert result["cached"] is False
    assert result["review_count"] == 2
    assert result["audience_rating"] == 8.0
    assert result["critic_rating"] == 9.0
    assert result["overall_rating"] == 8.5
    assert result["audience_summary"] == "New audience summary"

    conn.execute.assert_awaited_once()

@pytest.mark.asyncio
async def test_get_ai_review_summary_regenerates_when_source_changed(monkeypatch):
    """S2-F01-WB: Changed review source invalidates the cache."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    current_source_updated_at = datetime.now(timezone.utc)

    event_row = {
        "id": event_id,
        "title": "Test Event",
    }

    source_row = {
        "review_count": 3,
        "source_review_updated_at": current_source_updated_at,
    }

    cache_row = {
        "event_id": event_id,
        "generated_at": datetime.now(timezone.utc),
        "review_count": 2,
        "source_review_updated_at": current_source_updated_at - timedelta(hours=1),
        "audience_rating": 7.0,
        "critic_rating": 8.0,
        "overall_rating": 7.5,
        "audience_summary": "Old",
        "critic_summary": "Old",
        "overall_summary": "Old",
        "audience_liked": [],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }

    conn.fetchrow.side_effect = [
        event_row,
        source_row,
        cache_row,
    ]

    conn.fetch.return_value = [
        {
            "rating": 8.0,
            "headline": "Good",
            "content": "Audience review",
            "is_spoiler": False,
            "review_type": "audience",
        },
    ]

    ai_result = {
        "audience_summary": "Updated",
        "critic_summary": "No critics",
        "overall_summary": "Updated overall",
        "audience_liked": [],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }

    monkeypatch.setattr(
        reviews,
        "generate_summary",
        AsyncMock(return_value=ai_result),
    )

    result = await reviews.get_ai_review_summary(
        event_id=event_id,
        conn=conn,
    )

    assert result["cached"] is False
    assert result["audience_rating"] == 8.0
    assert result["critic_rating"] == 0.0
    assert result["overall_rating"] == 8.0
    assert result["audience_summary"] == "Updated"

    conn.execute.assert_awaited_once()

@pytest.mark.asyncio
async def test_get_ai_review_summary_ai_runtime_error_returns_503(monkeypatch):
    """S2-F01-WB: RuntimeError from AI service returns 503."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {"id": event_id, "title": "Test Event"},
        {
            "review_count": 1,
            "source_review_updated_at": datetime.now(timezone.utc),
        },
        None,
    ]

    conn.fetch.return_value = [
        {
            "rating": 8.0,
            "headline": "Good",
            "content": "Good review",
            "is_spoiler": False,
            "review_type": "audience",
        },
    ]

    monkeypatch.setattr(
        reviews,
        "generate_summary",
        AsyncMock(side_effect=RuntimeError("AI unavailable")),
    )

    with pytest.raises(HTTPException) as exc_info:
        await reviews.get_ai_review_summary(
            event_id=event_id,
            conn=conn,
        )

    assert exc_info.value.status_code == 503
    assert "temporarily unavailable" in exc_info.value.detail

@pytest.mark.asyncio
async def test_get_ai_review_summary_ai_generic_error_returns_502(monkeypatch):
    """S2-F01-WB: Unexpected AI error returns 502."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {"id": event_id, "title": "Test Event"},
        {
            "review_count": 1,
            "source_review_updated_at": datetime.now(timezone.utc),
        },
        None,
    ]

    conn.fetch.return_value = [
        {
            "rating": 8.0,
            "headline": "Good",
            "content": "Good review",
            "is_spoiler": False,
            "review_type": "audience",
        },
    ]

    monkeypatch.setattr(
        reviews,
        "generate_summary",
        AsyncMock(side_effect=Exception("Unexpected AI failure")),
    )

    with pytest.raises(HTTPException) as exc_info:
        await reviews.get_ai_review_summary(
            event_id=event_id,
            conn=conn,
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "Unable to generate AI review summary"

@pytest.mark.asyncio
async def test_get_ai_review_summary_no_reviews_returns_zero_ratings(monkeypatch):
    """S2-F01-WB: An event with no reviews gets zero ratings."""
    conn = AsyncMock()
    event_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {"id": event_id, "title": "Empty Event"},
        {
            "review_count": 0,
            "source_review_updated_at": None,
        },
        None,
    ]

    conn.fetch.return_value = []

    ai_result = {
        "audience_summary": "No audience reviews.",
        "critic_summary": "No critic reviews.",
        "overall_summary": "No reviews available.",
        "audience_liked": [],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }

    monkeypatch.setattr(
        reviews,
        "generate_summary",
        AsyncMock(return_value=ai_result),
    )

    result = await reviews.get_ai_review_summary(
        event_id=event_id,
        conn=conn,
    )

    assert result["cached"] is False
    assert result["review_count"] == 0
    assert result["audience_rating"] == 0.0
    assert result["critic_rating"] == 0.0
    assert result["overall_rating"] == 0.0

    conn.execute.assert_awaited_once()

@pytest.mark.asyncio
async def test_delete_review_not_found():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await reviews.delete_review(
            review_id=review_id,
            current_user={
                "id": uuid.uuid4(),
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"


@pytest.mark.asyncio
async def test_delete_review_owner_success():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()
    event_id = uuid.uuid4()

    review = {
        "id": review_id,
        "event_id": event_id,
        "user_id": user_id,
        "rating": 8.5,
        "headline": "Great movie",
        "content": "Really enjoyed it.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "version": 1,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.return_value = review
    conn.fetch.return_value = []
    conn.fetchval.return_value = 3

    result = await reviews.delete_review(
        review_id=review_id,
        current_user={
            "id": user_id,
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result == {"deleted": True}

    assert conn.fetchval.await_count == 1
    assert conn.execute.await_count == 2

    delete_call = conn.execute.await_args_list[-1]

    assert delete_call.args[0] == "DELETE FROM reviews WHERE id=$1"
    assert delete_call.args[1] == review_id


@pytest.mark.asyncio
async def test_delete_review_admin_success():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    review = {
        "id": review_id,
        "event_id": uuid.uuid4(),
        "user_id": owner_id,
        "rating": 9.0,
        "headline": "Excellent",
        "content": "Amazing.",
        "sections_json": {"story": "good"},
        "media_url": "https://example.com/review.jpg",
        "is_spoiler": True,
        "version": 2,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.return_value = review
    conn.fetch.return_value = []
    conn.fetchval.return_value = 0

    result = await reviews.delete_review(
        review_id=review_id,
        current_user={
            "id": admin_id,
            "roles": ["admin"],
        },
        conn=conn,
    )

    assert result == {"deleted": True}
    assert conn.execute.await_count == 2


@pytest.mark.asyncio
async def test_delete_review_unauthorized_user():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()

    review = {
        "id": review_id,
        "event_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
    }

    conn.fetchrow.return_value = review

    current_user = {
        "id": uuid.uuid4(),
        "roles": ["customer"],
    }

    with pytest.raises(HTTPException) as exc_info:
        await reviews.delete_review(
            review_id=review_id,
            current_user=current_user,
            conn=conn,
        )

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Not authorized to delete this review"

    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_review_manager_without_report_forbidden():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()

    review = {
        "id": review_id,
        "event_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
    }

    conn.fetchrow.return_value = review
    conn.fetchval.return_value = False

    current_user = {
        "id": uuid.uuid4(),
        "roles": ["manager"],
    }

    with pytest.raises(HTTPException) as exc_info:
        await reviews.delete_review(
            review_id=review_id,
            current_user=current_user,
            conn=conn,
        )

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Not authorized to delete this review"

    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_review_manager_with_report_success():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    manager_id = uuid.uuid4()

    review = {
        "id": review_id,
        "event_id": uuid.uuid4(),
        "user_id": owner_id,
        "rating": 7.5,
        "headline": "Good",
        "content": "Decent movie.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "version": 1,
        "published_at": None,
        "updated_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.return_value = review

    # First fetchval: whether the review has been reported.
    # Second fetchval: number of upvotes.
    conn.fetchval.side_effect = [True, 5]

    conn.fetch.return_value = []

    result = await reviews.delete_review(
        review_id=review_id,
        current_user={
            "id": manager_id,
            "roles": ["manager"],
        },
        conn=conn,
    )

    assert result == {"deleted": True}
    assert conn.fetchval.await_count == 2
    assert conn.execute.await_count == 2


@pytest.mark.asyncio
async def test_delete_review_snapshots_versions_comments_and_upvotes():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()

    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = transaction

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()

    review = {
        "id": review_id,
        "event_id": uuid.uuid4(),
        "user_id": owner_id,
        "rating": 8.0,
        "headline": "Good review",
        "content": "Good content",
        "sections_json": {"pros": ["acting"]},
        "media_url": None,
        "is_spoiler": False,
        "version": 3,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    version = {
        "version_number": 1,
        "rating": 7.0,
        "headline": "Old headline",
        "content": "Old content",
        "sections_json": '{"pros":["story"]}',
        "is_spoiler": False,
        "change_summary": "Initial version",
        "created_at": datetime.now(timezone.utc),
    }

    comment = {
        "id": uuid.uuid4(),
        "parent_comment_id": None,
        "user_id": uuid.uuid4(),
        "content": "Nice review",
        "is_pinned": False,
        "created_at": datetime.now(timezone.utc),
    }

    conn.fetchrow.return_value = review

    # First fetch: review versions
    # Second fetch: review comments
    conn.fetch.side_effect = [
        [version],
        [comment],
    ]

    conn.fetchval.return_value = 4

    result = await reviews.delete_review(
        review_id=review_id,
        current_user={
            "id": owner_id,
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result == {"deleted": True}

    # First execute = review_deletions snapshot INSERT
    insert_call = conn.execute.await_args_list[0]
    insert_args = insert_call.args

    assert insert_args[1] == review_id
    assert insert_args[2] == review["event_id"]
    assert insert_args[3] == owner_id

    # Snapshot arguments:
    # args[13] = versions_snapshot
    # args[14] = comments_snapshot
    # args[15] = upvotes_count
    versions_snapshot = json.loads(insert_args[13])
    comments_snapshot = json.loads(insert_args[14])

    assert versions_snapshot[0]["version_number"] == 1
    assert versions_snapshot[0]["headline"] == "Old headline"

    assert comments_snapshot[0]["content"] == "Nice review"
    assert comments_snapshot[0]["is_pinned"] is False

    assert insert_args[15] == 4

    # Second execute = DELETE FROM reviews
    delete_call = conn.execute.await_args_list[-1]

    assert delete_call.args[0] == "DELETE FROM reviews WHERE id=$1"
    assert delete_call.args[1] == review_id
@pytest.mark.asyncio
async def test_toggle_upvote_review_not_found():
    conn = MagicMock()

    conn.fetchval = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()

    conn.fetchval.return_value = False

    with pytest.raises(HTTPException) as exc_info:
        await reviews.toggle_upvote(
            review_id=review_id,
            current_user={"id": uuid.uuid4(), "roles": ["customer"]},
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"

    conn.fetchrow.assert_not_called()
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_upvote_remove_existing_upvote():
    conn = MagicMock()

    conn.fetchval = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()
    upvote_id = uuid.uuid4()

    # Review is visible.
    conn.fetchval.side_effect = [
        True,   # visible
        7,      # final upvote count
    ]

    conn.fetchrow.return_value = {
        "id": upvote_id,
    }

    result = await reviews.toggle_upvote(
        review_id=review_id,
        current_user={
            "id": user_id,
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result == {
        "upvoted": False,
        "upvotes_count": 7,
    }

    conn.fetchrow.assert_awaited_once_with(
        "SELECT id FROM review_upvotes WHERE review_id=$1 AND user_id=$2",
        review_id,
        user_id,
    )

    conn.execute.assert_awaited_once_with(
        "DELETE FROM review_upvotes WHERE id=$1",
        upvote_id,
    )

    assert conn.fetchval.await_count == 2


@pytest.mark.asyncio
async def test_toggle_upvote_add_new_upvote():
    conn = MagicMock()

    conn.fetchval = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()

    # Review is visible, then return the final count.
    conn.fetchval.side_effect = [
        True,
        8,
    ]

    # No existing upvote.
    conn.fetchrow.return_value = None

    result = await reviews.toggle_upvote(
        review_id=review_id,
        current_user={
            "id": user_id,
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result == {
        "upvoted": True,
        "upvotes_count": 8,
    }

    conn.fetchrow.assert_awaited_once_with(
        "SELECT id FROM review_upvotes WHERE review_id=$1 AND user_id=$2",
        review_id,
        user_id,
    )

    conn.execute.assert_awaited_once_with(
        "INSERT INTO review_upvotes (review_id, user_id) VALUES ($1, $2)",
        review_id,
        user_id,
    )

    assert conn.fetchval.await_count == 2


@pytest.mark.asyncio
async def test_list_review_versions_not_found():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()

    review_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await reviews.list_review_versions(
            review_id=review_id,
            current_user=None,
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"

    conn.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_review_versions_private_unauthorized():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    other_user_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "user_id": owner_id,
        "is_public": False,
    }

    with pytest.raises(HTTPException) as exc_info:
        await reviews.list_review_versions(
            review_id=review_id,
            current_user={
                "id": other_user_id,
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"

    conn.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_review_versions_private_owner():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    version_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    conn.fetchrow.return_value = {
        "user_id": owner_id,
        "is_public": False,
    }

    conn.fetch.return_value = [
        {
            "id": version_id,
            "review_id": review_id,
            "version_number": 2,
            "rating": 8.5,
            "headline": "Updated review",
            "content": "Updated content",
            "sections_json": '{"pros":"acting","cons":"pacing"}',
            "is_spoiler": True,
            "change_summary": "Updated after watching the movie again",
            "created_at": created_at,
        }
    ]

    result = await reviews.list_review_versions(
        review_id=review_id,
        current_user={
            "id": owner_id,
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert len(result) == 1

    version = result[0]

    assert version.id == str(version_id)
    assert version.review_id == str(review_id)
    assert version.version_number == 2
    assert version.rating == 8.5
    assert version.headline == "Updated review"
    assert version.content == "Updated content"

    assert version.sections_json == {
        "pros": "acting",
        "cons": "pacing",
    }

    assert version.is_spoiler is True
    assert version.change_summary == "Updated after watching the movie again"
    assert version.created_at == created_at

@pytest.mark.asyncio
async def test_list_review_versions_private_admin():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "user_id": owner_id,
        "is_public": False,
    }

    conn.fetch.return_value = []

    result = await reviews.list_review_versions(
        review_id=review_id,
        current_user={
            "id": admin_id,
            "roles": ["admin"],
        },
        conn=conn,
    )

    assert result == []

    conn.fetch.assert_awaited_once_with(
        "SELECT * FROM review_versions WHERE review_id=$1 ORDER BY version_number DESC",
        review_id,
    )


@pytest.mark.asyncio
async def test_list_review_versions_public_without_auth():
    conn = MagicMock()

    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock()

    review_id = uuid.uuid4()
    version_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    conn.fetchrow.return_value = {
        "user_id": uuid.uuid4(),
        "is_public": True,
    }

    conn.fetch.return_value = [
        {
            "id": version_id,
            "review_id": review_id,
            "version_number": 1,
            "rating": 7.0,
            "headline": "Original",
            "content": "Original content",
            "sections_json": None,
            "is_spoiler": False,
            "change_summary": "Initial version",
            "created_at": created_at,
        }
    ]

    result = await reviews.list_review_versions(
        review_id=review_id,
        current_user=None,
        conn=conn,
    )

    assert len(result) == 1

    version = result[0]

    assert version.id == str(version_id)
    assert version.review_id == str(review_id)
    assert version.version_number == 1
    assert version.rating == 7.0
    assert version.headline == "Original"
    assert version.content == "Original content"
    assert version.sections_json is None
    assert version.is_spoiler is False
    assert version.change_summary == "Initial version"
    assert version.created_at == created_at

@pytest.mark.asyncio
async def test_revert_review_version_review_not_found():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    version_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await reviews.revert_review_version(
            review_id=review_id,
            version_id=version_id,
            current_user={
                "id": uuid.uuid4(),
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Review not found"

    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_revert_review_version_unauthorized_user():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    version_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    other_user_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": review_id,
        "user_id": owner_id,
        "version": 2,
    }

    with pytest.raises(HTTPException) as exc:
        await reviews.revert_review_version(
            review_id=review_id,
            version_id=version_id,
            current_user={
                "id": other_user_id,
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 403
    assert exc.value.detail == "Not authorized (NFR-11)"

    assert conn.fetchrow.await_count == 1
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_revert_review_version_target_version_not_found():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    version_id = uuid.uuid4()
    owner_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": owner_id,
            "version": 2,
        },
        None,
    ]

    with pytest.raises(HTTPException) as exc:
        await reviews.revert_review_version(
            review_id=review_id,
            version_id=version_id,
            current_user={
                "id": owner_id,
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Version not found"

    assert conn.fetchrow.await_count == 2
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_revert_review_version_success():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    version_id = uuid.uuid4()
    owner_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": owner_id,
            "version": 2,
        },
        {
            "id": version_id,
            "review_id": review_id,
            "version_number": 1,
            "rating": 8.5,
            "headline": "Original review",
            "content": "Original content",
            "sections_json": '{"pros":"acting","cons":"pacing"}',
            "is_spoiler": False,
        },
    ]

    result = await reviews.revert_review_version(
        review_id=review_id,
        version_id=version_id,
        current_user={
            "id": owner_id,
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result == {
        "message": "Successfully reverted to Version 1"
    }

    assert conn.fetchrow.await_count == 2
    assert conn.execute.await_count == 2

    # Verify creation of the new review version.
    insert_call = conn.execute.await_args_list[0]

    assert "INSERT INTO review_versions" in insert_call.args[0]
    assert insert_call.args[1:] == (
        review_id,
        3,  # existing version 2 + 1
        8.5,
        "Original review",
        "Original content",
        '{"pros":"acting","cons":"pacing"}',
        False,
        "Reverted to Version 1",
    )

    # Verify that the current review was updated.
    update_call = conn.execute.await_args_list[1]

    assert "UPDATE reviews" in update_call.args[0]
    assert update_call.args[1:] == (
        8.5,
        "Original review",
        "Original content",
        '{"pros":"acting","cons":"pacing"}',
        False,
        3,
        review_id,
    )

@pytest.mark.asyncio
async def test_post_comment_review_not_found():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    body = reviews.CommentCreate(
        content="Great review!",
        parent_comment_id=None,
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.post_comment(
            review_id=review_id,
            body=body,
            current_user={
                "id": user_id,
                "name": "Test User",
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Review not found"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_post_comment_private_review_not_found():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": review_id,
        "user_id": uuid.uuid4(),
        "is_public": False,
    }

    body = reviews.CommentCreate(
        content="Private review comment",
        parent_comment_id=None,
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.post_comment(
            review_id=review_id,
            body=body,
            current_user={
                "id": user_id,
                "name": "Test User",
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Review not found"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_post_comment_top_level_success():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    review_author_id = uuid.uuid4()
    user_id = uuid.uuid4()
    comment_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": review_author_id,
            "is_public": True,
        },
        {
            "id": comment_id,
            "review_id": review_id,
            "user_id": user_id,
            "content": "Great review!",
            "is_pinned": False,
            "created_at": created_at,
            "parent_comment_id": None,
        },
    ]

    body = reviews.CommentCreate(
        content="Great review!",
        parent_comment_id=None,
    )

    result = await reviews.post_comment(
        review_id=review_id,
        body=body,
        current_user={
            "id": user_id,
            "name": "Test User",
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result.id == str(comment_id)
    assert result.review_id == str(review_id)
    assert result.user_id == str(user_id)
    assert result.content == "Great review!"
    assert result.is_pinned is False
    assert result.author_name == "Test User"
    assert result.author_avatar is None
    assert result.is_critic is False
    assert result.parent_comment_id is None
    assert result.is_review_author is False

    assert conn.fetchrow.await_count == 2

    insert_call = conn.fetchrow.await_args_list[1]
    assert insert_call.args[1:] == (
        review_id,
        user_id,
        "Great review!",
        None,
    )


@pytest.mark.asyncio
async def test_post_comment_parent_not_found():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()
    parent_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": uuid.uuid4(),
            "is_public": True,
        },
        None,
    ]

    body = reviews.CommentCreate(
        content="Reply",
        parent_comment_id=parent_id,
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.post_comment(
            review_id=review_id,
            body=body,
            current_user={
                "id": user_id,
                "name": "Test User",
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Comment to reply to was not found on this review"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_post_comment_parent_belongs_to_different_review():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    other_review_id = uuid.uuid4()
    user_id = uuid.uuid4()
    parent_id = uuid.uuid4()

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": uuid.uuid4(),
            "is_public": True,
        },
        {
            "id": parent_id,
            "review_id": other_review_id,
            "parent_comment_id": None,
        },
    ]

    body = reviews.CommentCreate(
        content="Reply",
        parent_comment_id=parent_id,
    )

    with pytest.raises(HTTPException) as exc:
        await reviews.post_comment(
            review_id=review_id,
            body=body,
            current_user={
                "id": user_id,
                "name": "Test User",
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Comment to reply to was not found on this review"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_post_comment_reply_to_reply_attaches_to_original_comment():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    review_author_id = uuid.uuid4()
    user_id = uuid.uuid4()
    parent_id = uuid.uuid4()
    original_comment_id = uuid.uuid4()
    new_comment_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": review_author_id,
            "is_public": True,
        },
        {
            "id": parent_id,
            "review_id": review_id,
            "parent_comment_id": original_comment_id,
        },
        {
            "id": new_comment_id,
            "review_id": review_id,
            "user_id": user_id,
            "content": "Nested reply",
            "is_pinned": False,
            "created_at": created_at,
            "parent_comment_id": original_comment_id,
        },
    ]

    body = reviews.CommentCreate(
        content="Nested reply",
        parent_comment_id=parent_id,
    )

    result = await reviews.post_comment(
        review_id=review_id,
        body=body,
        current_user={
            "id": user_id,
            "name": "Test User",
            "roles": ["customer"],
        },
        conn=conn,
    )

    assert result.id == str(new_comment_id)
    assert result.parent_comment_id == str(original_comment_id)
    assert result.is_critic is False

    insert_call = conn.fetchrow.await_args_list[2]
    assert insert_call.args[1:] == (
        review_id,
        user_id,
        "Nested reply",
        original_comment_id,
    )


@pytest.mark.asyncio
async def test_post_comment_critic_user_is_marked_as_critic():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    review_id = uuid.uuid4()
    review_author_id = uuid.uuid4()
    user_id = uuid.uuid4()
    comment_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    conn.fetchrow.side_effect = [
        {
            "id": review_id,
            "user_id": review_author_id,
            "is_public": True,
        },
        {
            "id": comment_id,
            "review_id": review_id,
            "user_id": user_id,
            "content": "Expert opinion",
            "is_pinned": False,
            "created_at": created_at,
            "parent_comment_id": None,
        },
    ]

    body = reviews.CommentCreate(
        content="Expert opinion",
        parent_comment_id=None,
    )

    result = await reviews.post_comment(
        review_id=review_id,
        body=body,
        current_user={
            "id": user_id,
            "name": "Critic User",
            "roles": ["critic"],
        },
        conn=conn,
    )

    assert result.is_critic is True
    assert result.is_review_author is False

@pytest.mark.asyncio
async def test_toggle_pin_comment_not_found():
    """Returns 404 when the comment does not exist."""
    comment_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock()

    current_user = {
        "id": uuid.uuid4(),
        "roles": ["customer"],
    }

    with pytest.raises(HTTPException) as exc_info:
        await toggle_pin_comment(
            comment_id=comment_id,
            current_user=current_user,
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Comment not found"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_pin_comment_unauthorized_user():
    """Only the review author or an admin can pin comments."""
    comment_id = uuid.uuid4()
    review_author_id = uuid.uuid4()
    current_user_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": comment_id,
        "review_author_id": review_author_id,
        "parent_comment_id": None,
        "is_pinned": False,
    })
    conn.execute = AsyncMock()

    current_user = {
        "id": current_user_id,
        "roles": ["customer"],
    }

    with pytest.raises(HTTPException) as exc_info:
        await toggle_pin_comment(
            comment_id=comment_id,
            current_user=current_user,
            conn=conn,
        )

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Only review author can pin comments (FR-19)"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_pin_comment_reply_forbidden():
    """Replies cannot be pinned; only top-level comments can be pinned."""
    comment_id = uuid.uuid4()
    review_author_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": comment_id,
        "review_author_id": review_author_id,
        "parent_comment_id": uuid.uuid4(),
        "is_pinned": False,
    })
    conn.execute = AsyncMock()

    current_user = {
        "id": review_author_id,
        "roles": [],
    }

    with pytest.raises(HTTPException) as exc_info:
        await toggle_pin_comment(
            comment_id=comment_id,
            current_user=current_user,
            conn=conn,
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Only top-level comments can be pinned"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_pin_comment_pins_top_level_comment():
    """Authorized review author can pin an unpinned top-level comment."""
    comment_id = uuid.uuid4()
    review_author_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": comment_id,
        "review_author_id": review_author_id,
        "parent_comment_id": None,
        "is_pinned": False,
    })
    conn.execute = AsyncMock()

    current_user = {
        "id": review_author_id,
        "roles": [],
    }

    result = await toggle_pin_comment(
        comment_id=comment_id,
        current_user=current_user,
        conn=conn,
    )

    assert result == {
        "id": str(comment_id),
        "is_pinned": True,
    }

    conn.execute.assert_awaited_once_with(
        "UPDATE review_comments SET is_pinned=$1 WHERE id=$2",
        True,
        comment_id,
    )


@pytest.mark.asyncio
async def test_toggle_pin_comment_unpins_top_level_comment():
    """Authorized admin can unpin an already pinned top-level comment."""
    comment_id = uuid.uuid4()
    review_author_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": comment_id,
        "review_author_id": review_author_id,
        "parent_comment_id": None,
        "is_pinned": True,
    })
    conn.execute = AsyncMock()

    current_user = {
        "id": uuid.uuid4(),
        "roles": ["admin"],
    }

    result = await toggle_pin_comment(
        comment_id=comment_id,
        current_user=current_user,
        conn=conn,
    )

    assert result == {
        "id": str(comment_id),
        "is_pinned": False,
    }

    conn.execute.assert_awaited_once_with(
        "UPDATE review_comments SET is_pinned=$1 WHERE id=$2",
        False,
        comment_id,
    )
@pytest.mark.asyncio
async def test_export_review_not_found():
    """Returns 404 when the requested review does not exist."""
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as exc_info:
        await export_review(
            review_id=review_id,
            format="txt",
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"


@pytest.mark.asyncio
async def test_export_review_txt_certified_fresh_with_publication():
    """Exports a public review as plain text with publication and Certified Fresh rating."""
    review_id = uuid.uuid4()
    published_at = datetime(2026, 5, 15, 14, 30)

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": review_id,
        "event_title": "Interstellar Re-release",
        "author_name": "John Critic",
        "publication": "Film Daily",
        "published_at": published_at,
        "rating": 8.5,
        "headline": "A masterpiece",
        "content": "An outstanding cinematic experience.",
    })

    response = await export_review(
        review_id=review_id,
        format="txt",
        conn=conn,
    )

    assert response.status_code == 200
    assert response.media_type == "text/plain"

    assert "# Interstellar Re-release — Film Critique" in response.body.decode()
    assert "By John Critic (Film Daily)" in response.body.decode()
    assert "Published: May 15, 2026" in response.body.decode()
    assert "Rating: 8.5/10 (Certified Fresh)" in response.body.decode()
    assert 'Headline / Verdict\n"A masterpiece"' in response.body.decode()
    assert "An outstanding cinematic experience." in response.body.decode()

    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="critique-{review_id}.txt"'
    )


@pytest.mark.asyncio
async def test_export_review_markdown_rotten_without_publication():
    """Exports markdown using the fallback publication name and Rotten rating."""
    review_id = uuid.uuid4()
    published_at = datetime(2026, 6, 20, 10, 0)

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": review_id,
        "event_title": "A Mediocre Movie",
        "author_name": "Jane Critic",
        "publication": None,
        "published_at": published_at,
        "rating": 5.5,
        "headline": "Not quite there",
        "content": "The film has some good moments but lacks consistency.",
    })

    response = await export_review(
        review_id=review_id,
        format="markdown",
        conn=conn,
    )

    assert response.status_code == 200
    assert response.media_type == "text/markdown"

    body = response.body.decode()

    assert "# A Mediocre Movie — Film Critique" in body
    assert "By Jane Critic (Independent Film Critic)" in body
    assert "Published: June 20, 2026" in body
    assert "Rating: 5.5/10 (Rotten)" in body
    assert '"Not quite there"' in body
    assert "The film has some good moments but lacks consistency." in body

    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="critique-{review_id}.markdown"'
    )
@pytest.mark.asyncio
async def test_report_review_not_found():
    conn = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    body = ReportCreate(
        reason="spam",
        details="Spam review"
    )

    with pytest.raises(HTTPException) as exc_info:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": user_id, "roles": ["customer"]},
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"


@pytest.mark.asyncio
async def test_report_review_private_review_not_found():
    conn = AsyncMock()

    review_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    reporter_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "user_id": owner_id,
        "is_public": False,
    }

    body = ReportCreate(
        reason="abusive",
        details="Private review"
    )

    with pytest.raises(HTTPException) as exc_info:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": reporter_id, "roles": ["customer"]},
            conn=conn,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Review not found"


@pytest.mark.asyncio
async def test_report_review_own_review_forbidden():
    conn = AsyncMock()

    review_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "user_id": user_id,
        "is_public": True,
    }

    body = ReportCreate(
        reason="spam",
        details="My own review"
    )

    with pytest.raises(HTTPException) as exc_info:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": user_id, "roles": ["customer"]},
            conn=conn,
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "You cannot report your own review"


@pytest.mark.asyncio
async def test_report_review_success_with_details():
    conn = AsyncMock()

    review_id = uuid.uuid4()
    review_owner_id = uuid.uuid4()
    reporter_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "user_id": review_owner_id,
        "is_public": True,
    }

    conn.execute.return_value = "INSERT 0 1"

    body = ReportCreate(
        reason="abusive",
        details="   This review contains abusive language.   "
    )

    result = await report_review(
        review_id=review_id,
        body=body,
        current_user={"id": reporter_id, "roles": ["customer"]},
        conn=conn,
    )

    assert result == {"reported": True}

    conn.execute.assert_awaited_once()

    args = conn.execute.await_args.args

    assert args[1] == review_id
    assert args[2] == reporter_id
    assert args[3] == "abusive"
    assert args[4] == "This review contains abusive language."


@pytest.mark.asyncio
async def test_report_review_duplicate_returns_conflict():
    conn = AsyncMock()

    review_id = uuid.uuid4()
    review_owner_id = uuid.uuid4()
    reporter_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "user_id": review_owner_id,
        "is_public": True,
    }

    conn.execute.side_effect = asyncpg.UniqueViolationError()

    body = ReportCreate(
        reason="spam",
        details="Duplicate report"
    )

    with pytest.raises(HTTPException) as exc_info:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": reporter_id, "roles": ["customer"]},
            conn=conn,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "You have already reported this review"

@pytest.mark.asyncio
async def test_get_optional_user_without_auth():
    result = await get_optional_user(auth=None, conn=MagicMock())

    assert result is None


@pytest.mark.asyncio
async def test_get_optional_user_with_empty_credentials():
    auth = MagicMock()
    auth.credentials = ""

    result = await get_optional_user(auth=auth, conn=MagicMock())

    assert result is None


@pytest.mark.asyncio
async def test_get_optional_user_unverified_email(monkeypatch):
    auth = MagicMock()
    auth.credentials = "firebase-token"

    monkeypatch.setattr(
        reviews_module,
        "verify_firebase_token",
        lambda token: {"uid": "firebase-uid"},
    )
    monkeypatch.setattr(
        reviews_module,
        "is_email_verified",
        lambda decoded: False,
    )

    conn = MagicMock()

    result = await get_optional_user(auth=auth, conn=conn)

    assert result is None
    conn.fetchrow.assert_not_called()


@pytest.mark.asyncio
async def test_get_optional_user_unknown_user(monkeypatch):
    auth = MagicMock()
    auth.credentials = "firebase-token"

    monkeypatch.setattr(
        reviews_module,
        "verify_firebase_token",
        lambda token: {"uid": "firebase-uid"},
    )
    monkeypatch.setattr(
        reviews_module,
        "is_email_verified",
        lambda decoded: True,
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)

    result = await get_optional_user(auth=auth, conn=conn)

    assert result is None


@pytest.mark.asyncio
async def test_get_optional_user_inactive_user(monkeypatch):
    auth = MagicMock()
    auth.credentials = "firebase-token"

    monkeypatch.setattr(
        reviews_module,
        "verify_firebase_token",
        lambda token: {"uid": "firebase-uid"},
    )
    monkeypatch.setattr(
        reviews_module,
        "is_email_verified",
        lambda decoded: True,
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": uuid.uuid4(),
            "firebase_uid": "firebase-uid",
            "name": "Pending User",
            "email": "pending@example.com",
            "phone": None,
            "status": "pending",
            "is_verified": False,
            "publication": None,
            "avatar_url": None,
            "bio": None,
            "roles": ["customer"],
        }
    )

    result = await get_optional_user(auth=auth, conn=conn)

    assert result is None


@pytest.mark.asyncio
async def test_get_optional_user_active_user(monkeypatch):
    auth = MagicMock()
    auth.credentials = "firebase-token"

    user_id = uuid.uuid4()

    monkeypatch.setattr(
        reviews_module,
        "verify_firebase_token",
        lambda token: {"uid": "firebase-uid"},
    )
    monkeypatch.setattr(
        reviews_module,
        "is_email_verified",
        lambda decoded: True,
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": user_id,
            "firebase_uid": "firebase-uid",
            "name": "Active User",
            "email": "user@example.com",
            "phone": "1234567890",
            "status": "active",
            "is_verified": True,
            "publication": "Film Weekly",
            "avatar_url": "https://example.com/avatar.jpg",
            "bio": "Film critic",
            "roles": ["critic"],
        }
    )

    result = await get_optional_user(auth=auth, conn=conn)

    assert result["id"] == user_id
    assert result["firebase_uid"] == "firebase-uid"
    assert result["name"] == "Active User"
    assert result["email"] == "user@example.com"
    assert result["roles"] == ["critic"]


@pytest.mark.asyncio
async def test_get_optional_user_active_user_without_roles(monkeypatch):
    auth = MagicMock()
    auth.credentials = "firebase-token"

    user_id = uuid.uuid4()

    monkeypatch.setattr(
        reviews_module,
        "verify_firebase_token",
        lambda token: {"uid": "firebase-uid"},
    )
    monkeypatch.setattr(
        reviews_module,
        "is_email_verified",
        lambda decoded: True,
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": user_id,
            "firebase_uid": "firebase-uid",
            "name": "Active User",
            "email": "user@example.com",
            "phone": None,
            "status": "active",
            "is_verified": False,
            "publication": None,
            "avatar_url": None,
            "bio": None,
            "roles": None,
        }
    )

    result = await get_optional_user(auth=auth, conn=conn)

    assert result["roles"] == []


@pytest.mark.asyncio
async def test_get_optional_user_exception_returns_none(monkeypatch):
    auth = MagicMock()
    auth.credentials = "firebase-token"

    monkeypatch.setattr(
        reviews_module,
        "verify_firebase_token",
        lambda token: (_ for _ in ()).throw(RuntimeError("Firebase failure")),
    )

    conn = MagicMock()

    result = await get_optional_user(auth=auth, conn=conn)

    assert result is None

def test_require_moderator_rejects_customer():
    user = {
        "id": uuid.uuid4(),
        "roles": ["customer"],
    }

    with pytest.raises(HTTPException) as exc:
        require_moderator(user)

    assert exc.value.status_code == 403
    assert exc.value.detail == "Managers only"


def test_require_moderator_accepts_manager():
    user = {
        "id": uuid.uuid4(),
        "roles": ["manager"],
    }

    result = require_moderator(user)

    assert result == user


def test_require_moderator_accepts_admin():
    user = {
        "id": uuid.uuid4(),
        "roles": ["admin"],
    }

    result = require_moderator(user)

    assert result == user


def test_require_moderator_accepts_user_with_both_roles():
    user = {
        "id": uuid.uuid4(),
        "roles": ["customer", "manager", "admin"],
    }

    result = require_moderator(user)

    assert result == user

@pytest.mark.asyncio
async def test_list_review_reports_empty():
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])

    moderator = {
        "id": uuid.uuid4(),
        "roles": ["manager"],
    }

    result = await list_review_reports(
        status_filter="open",
        moderator=moderator,
        conn=conn,
    )

    assert result == {"items": []}
    conn.fetch.assert_awaited_once()
@pytest.mark.asyncio
async def test_list_review_reports_single_open_report():
    review_id = uuid.uuid4()
    report_id = uuid.uuid4()
    event_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)

    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": report_id,
                "review_id": review_id,
                "reason": "spam",
                "details": "This appears to be spam",
                "status": "open",
                "created_at": created_at,
                "reporter_name": "Reporter",
                "rating": 8.0,
                "headline": "Great movie",
                "content": "Very good film",
                "is_spoiler": False,
                "event_id": event_id,
                "event_title": "Test Movie",
                "author_name": "Reviewer",
                "is_public": True,
            }
        ]
    )

    result = await list_review_reports(
        status_filter="open",
        moderator={"id": uuid.uuid4(), "roles": ["manager"]},
        conn=conn,
    )

    assert len(result["items"]) == 1

    item = result["items"][0]

    assert item["review_id"] == str(review_id)
    assert item["event_id"] == str(event_id)
    assert item["event_title"] == "Test Movie"
    assert item["author_name"] == "Reviewer"
    assert item["rating"] == 8.0
    assert item["headline"] == "Great movie"
    assert item["content"] == "Very good film"
    assert item["is_spoiler"] is False
    assert item["is_public"] is True
    assert item["open_count"] == 1
    assert len(item["reports"]) == 1

    report = item["reports"][0]

    assert report["id"] == str(report_id)
    assert report["reason"] == "spam"
    assert report["details"] == "This appears to be spam"
    assert report["status"] == "open"
    assert report["reporter_name"] == "Reporter"
    assert report["created_at"] == created_at.isoformat()
@pytest.mark.asyncio
async def test_list_review_reports_groups_multiple_reports_for_same_review():
    review_id = uuid.uuid4()
    event_id = uuid.uuid4()

    created_at_1 = datetime.now(timezone.utc)
    created_at_2 = created_at_1 + timedelta(minutes=5)

    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": uuid.uuid4(),
                "review_id": review_id,
                "reason": "spam",
                "details": "First report",
                "status": "open",
                "created_at": created_at_1,
                "reporter_name": "Reporter One",
                "rating": 7.0,
                "headline": "Good",
                "content": "Good movie",
                "is_spoiler": False,
                "event_id": event_id,
                "event_title": "Movie",
                "author_name": "Reviewer",
                "is_public": True,
            },
            {
                "id": uuid.uuid4(),
                "review_id": review_id,
                "reason": "off_topic",
                "details": "Second report",
                "status": "reviewed",
                "created_at": created_at_2,
                "reporter_name": "Reporter Two",
                "rating": 7.0,
                "headline": "Good",
                "content": "Good movie",
                "is_spoiler": False,
                "event_id": event_id,
                "event_title": "Movie",
                "author_name": "Reviewer",
                "is_public": True,
            },
        ]
    )

    result = await list_review_reports(
        status_filter="all",
        moderator={"id": uuid.uuid4(), "roles": ["manager"]},
        conn=conn,
    )

    assert len(result["items"]) == 1

    item = result["items"][0]

    assert item["review_id"] == str(review_id)
    assert item["open_count"] == 1
    assert len(item["reports"]) == 2

    assert item["reports"][0]["status"] == "open"
    assert item["reports"][1]["status"] == "reviewed"
@pytest.mark.asyncio
async def test_list_review_reports_all_statuses_does_not_filter_open():
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])

    await list_review_reports(
        status_filter="all",
        moderator={"id": uuid.uuid4(), "roles": ["manager"]},
        conn=conn,
    )

    query = conn.fetch.call_args.args[0]

    assert "WHERE rp.status = 'open'" not in query
@pytest.mark.asyncio
async def test_resolve_review_reports_no_open_reports():
    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 0")

    review_id = uuid.uuid4()

    body = ReportResolve(status="dismissed")

    with pytest.raises(HTTPException) as exc:
        await resolve_review_reports(
            review_id=review_id,
            body=body,
            moderator={
                "id": uuid.uuid4(),
                "roles": ["manager"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "No open reports for this review"


@pytest.mark.asyncio
async def test_resolve_review_reports_success():
    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 3")

    review_id = uuid.uuid4()
    moderator_id = uuid.uuid4()

    body = ReportResolve(status="reviewed")

    result = await resolve_review_reports(
        review_id=review_id,
        body=body,
        moderator={
            "id": moderator_id,
            "roles": ["manager"],
        },
        conn=conn,
    )

    assert result == {
        "updated": 3,
        "status": "reviewed",
    }
    conn.execute.assert_awaited_once()
@pytest.mark.asyncio
async def test_get_critic_profile_user_not_found():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as exc:
        await get_critic_profile(
            critic_id=uuid.uuid4(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Critic not found"


@pytest.mark.asyncio
async def test_get_critic_profile_non_critic_user():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": uuid.uuid4(),
            "name": "Customer",
            "email": "customer@example.com",
            "bio": None,
            "avatar_url": None,
            "publication": None,
            "roles": ["customer"],
        }
    )

    with pytest.raises(HTTPException) as exc:
        await get_critic_profile(
            critic_id=uuid.uuid4(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "User is not an approved critic"


@pytest.mark.asyncio
async def test_get_critic_profile_user_without_roles():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": uuid.uuid4(),
            "name": "User",
            "email": "user@example.com",
            "bio": None,
            "avatar_url": None,
            "publication": None,
            "roles": None,
        }
    )

    with pytest.raises(HTTPException) as exc:
        await get_critic_profile(
            critic_id=uuid.uuid4(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "User is not an approved critic"

@pytest.mark.asyncio
async def test_get_critic_profile_invalid_sections_json():
    critic_id = uuid.uuid4()
    event_id = uuid.uuid4()
    review_id = uuid.uuid4()

    conn = MagicMock()

    conn.fetchrow = AsyncMock(
        return_value={
            "id": critic_id,
            "name": "Critic",
            "email": "critic@example.com",
            "bio": "Film critic",
            "avatar_url": None,
            "publication": "Film Weekly",
            "roles": ["critic"],
        }
    )

    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": review_id,
                "event_id": event_id,
                "rating": 8.0,
                "headline": "Great movie",
                "content": "Excellent film",
                "sections_json": "{invalid-json",
                "media_url": None,
                "is_spoiler": False,
                "version": 1,
                "published_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
                "event_title": "Test Movie",
                "event_poster": None,
                "event_genre": "Drama",
            }
        ]
    )

    # The exact return assertions depend on CriticProfileOut,
    # but the important point is that malformed JSON must not raise.
    result = await get_critic_profile(
        critic_id=critic_id,
        conn=conn,
    )

    assert result is not None

@pytest.mark.asyncio
async def test_get_critic_profile_valid_sections_json():
    critic_id = uuid.uuid4()
    event_id = uuid.uuid4()
    review_id = uuid.uuid4()

    conn = MagicMock()

    conn.fetchrow = AsyncMock(
        return_value={
            "id": critic_id,
            "name": "Critic",
            "email": "critic@example.com",
            "bio": "Film critic",
            "avatar_url": None,
            "publication": "Film Weekly",
            "roles": ["critic"],
        }
    )

    conn.fetch = AsyncMock(
        return_value=[
            {
                "id": review_id,
                "event_id": event_id,
                "rating": 8.0,
                "headline": "Great movie",
                "content": "Excellent film",
                "sections_json": '{"pros":"acting","cons":"pacing"}',
                "media_url": None,
                "is_spoiler": False,
                "version": 1,
                "published_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
                "event_title": "Test Movie",
                "event_poster": None,
                "event_genre": "Drama",
            }
        ]
    )

    result = await get_critic_profile(
        critic_id=critic_id,
        conn=conn,
    )

    assert result is not None
@pytest.mark.asyncio
async def test_update_review_published_cannot_become_draft():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": review_id,
            "user_id": "user-1",
            "rating": 8.0,
            "headline": "Good",
            "content": "Good movie review",
            "sections_json": None,
            "media_url": None,
            "is_spoiler": False,
            "is_draft": False,
            "is_scheduled": False,
            "scheduled_for": None,
            "published_at": datetime.now(timezone.utc),
            "version": 1,
        }
    )

    body = UpdateReviewRequest(
        is_draft=True,
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(
            review_id=review_id,
            body=body,
            current_user={
                "id": "user-1",
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "A published review cannot be turned back into a draft"
@pytest.mark.asyncio
async def test_update_review_already_published_cannot_publish_again():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": review_id,
            "user_id": "user-1",
            "rating": 8.0,
            "headline": "Good",
            "content": "Good movie review",
            "sections_json": None,
            "media_url": None,
            "is_spoiler": False,
            "is_draft": False,
            "is_scheduled": False,
            "scheduled_for": None,
            "published_at": datetime.now(timezone.utc),
            "version": 1,
        }
    )

    body = UpdateReviewRequest(
        publish_now=True,
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(
            review_id=review_id,
            body=body,
            current_user={
                "id": "user-1",
                "roles": ["customer"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "This review is already published"
@pytest.mark.asyncio
async def test_update_review_published_cannot_be_scheduled():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": review_id,
            "user_id": "user-1",
            "rating": 8.0,
            "headline": "Good",
            "content": "Good movie review",
            "sections_json": None,
            "media_url": None,
            "is_spoiler": False,
            "is_draft": False,
            "is_scheduled": False,
            "scheduled_for": None,
            "published_at": datetime.now(timezone.utc),
            "version": 1,
        }
    )

    future = datetime.now(timezone.utc) + timedelta(hours=1)

    body = UpdateReviewRequest(
        scheduled_for=future,
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(
            review_id=review_id,
            body=body,
            current_user={
                "id": "user-1",
                "roles": ["admin"],
            },
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "Only a draft or scheduled review can be scheduled"
@pytest.mark.asyncio
async def test_update_review_draft_can_be_published():
    review_id = uuid.uuid4()
    event_id = uuid.uuid4()

    conn = MagicMock()

    conn.fetchrow = AsyncMock(
        side_effect=[
            {
                "id": review_id,
                "event_id": event_id,
                "user_id": "user-1",
                "rating": 8.0,
                "headline": "Good",
                "content": "This is a sufficiently long review content for testing.",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": True,
                "is_scheduled": False,
                "scheduled_for": None,
                "published_at": None,
                "updated_at": datetime.now(timezone.utc),
                "version": 1,
            },
            {
                "id": review_id,
                "event_id": event_id,
                "user_id": "user-1",
                "rating": 8.0,
                "headline": "Good",
                "content": "This is a sufficiently long review content for testing.",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": False,
                "is_scheduled": False,
                "scheduled_for": None,
                "published_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
                "version": 2,
            },
        ]
    )

    conn.execute = AsyncMock(return_value="UPDATE 1")

    body = UpdateReviewRequest(
        publish_now=True,
    )

    result = await update_review(
        review_id=review_id,
        body=body,
        current_user={
            "id": "user-1",
            "name": "Test User",
            "email": "test@example.com",
            "roles": ["customer"],
            "is_verified": False,
        },
        conn=conn,
    )

    assert result is not None
    conn.execute.assert_awaited()
@pytest.mark.asyncio
async def test_update_review_draft_can_be_scheduled():
    review_id = uuid.uuid4()
    event_id = uuid.uuid4()

    future = datetime.now(timezone.utc) + timedelta(hours=2)

    conn = MagicMock()

    conn.fetchrow = AsyncMock(
        side_effect=[
            {
                "id": review_id,
                "event_id": event_id,
                "user_id": "user-1",
                "rating": 8.0,
                "headline": "Good",
                "content": "This critic review contains enough words to satisfy the minimum critic review length requirement while testing future scheduling behavior. The content intentionally remains unchanged so the test exercises only the scheduling state transition and publication timestamp logic.",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": True,
                "is_scheduled": False,
                "scheduled_for": None,
                "published_at": None,
                "updated_at": datetime.now(timezone.utc),
                "version": 2,
            },
            {
                "id": review_id,
                "event_id": event_id,
                "user_id": "user-1",
                "rating": 8.0,
                "headline": "Good",
                "content": "This critic review contains enough words to satisfy the minimum critic review length requirement while testing future scheduling behavior. The content intentionally remains unchanged so the test exercises only the scheduling state transition and publication timestamp logic.",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": False,
                "is_scheduled": True,
                "scheduled_for": future,
                "published_at": future,
                "updated_at": datetime.now(timezone.utc),
                "version": 2,
            },
        ]
    )

    conn.execute = AsyncMock(return_value="UPDATE 1")

    body = UpdateReviewRequest(
        scheduled_for=future,
    )

    result = await update_review(
        review_id=review_id,
        body=body,
        current_user={
            "id": "user-1",
            "name": "Test Critic",
            "email": "critic@example.com",
            "roles": ["critic"],
            "is_verified": True,
            "publication": "Test Publication",
            "is_approved_critic": True,
        },
        conn=conn,
    )

    assert result is not None
    conn.execute.assert_awaited()
@pytest.mark.asyncio
async def test_update_review_not_found():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Test User",
        "email": "test@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest(
        headline="Updated headline"
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 404
    assert exc.value.detail == "Review not found"
@pytest.mark.asyncio
async def test_update_review_unauthorized_user():
    review_id = uuid.uuid4()

    review = make_update_review_row(user_id="owner-1")

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "different-user",
        "name": "Other User",
        "email": "other@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest(
        headline="Updated headline"
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 403
    assert "Not authorized to edit" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_non_critic_cannot_add_sections():
    review_id = uuid.uuid4()

    review = make_update_review_row(user_id="user-1")

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest(
        sections={"pros": "Great acting"}
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 403
    assert "structured sections" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_non_critic_cannot_add_media():
    review_id = uuid.uuid4()

    review = make_update_review_row(user_id="user-1")

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest(
        media_url="https://example.com/image.jpg"
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 403
    assert "attach media" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_non_critic_cannot_schedule():
    review_id = uuid.uuid4()

    review = make_update_review_row(user_id="user-1")

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
    }

    future_time = datetime.now(timezone.utc) + timedelta(minutes=10)

    body = UpdateReviewRequest(
        scheduled_for=future_time
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 403
    assert "schedule reviews" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_critic_too_few_words():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="critic-1",
        content="This is an old review with enough words."
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "critic-1",
        "name": "Critic",
        "email": "critic@example.com",
        "roles": ["critic"],
        "is_verified": True,
        "publication": "Film Daily",
    }

    # Pydantic requires >=10 characters, while the endpoint requires >=10 words.
    body = UpdateReviewRequest(content="This review")

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert "at least" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_critic_too_many_words():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="critic-1",
        content="Existing review with sufficient words."
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "critic-1",
        "name": "Critic",
        "email": "critic@example.com",
        "roles": ["critic"],
        "is_verified": True,
        "publication": "Film Daily",
    }

    long_content = " ".join(["word"] * 1001)

    body = UpdateReviewRequest(
        content=long_content
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert "cannot exceed" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_critic_invalid_media_url():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="critic-1",
        content="Existing review with enough words to satisfy validation."
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "critic-1",
        "name": "Critic",
        "email": "critic@example.com",
        "roles": ["critic"],
        "is_verified": True,
    }

    body = UpdateReviewRequest(
        content=(
            "This updated critic review contains more than enough words "
            "to satisfy the minimum word count validation."
        ),
        media_url="ftp://invalid.example.com/image.jpg"
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert "valid URL" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_draft_to_publish():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="user-1",
        is_draft=True
    )

    updated = make_updated_review_row(
        review,
        is_draft=False,
        scheduled_for=None,
        version=2
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[review, updated]
    )
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
        "is_verified": False,
    }

    body = UpdateReviewRequest(
        content="This is an updated review with enough content.",
        publish_now=True
    )

    result = await update_review(
        review_id,
        body,
        current_user,
        conn
    )

    assert result.id == str(updated["id"])
    assert result.is_draft is False
    assert result.version == 2

    # Content changed, so historical version should be recorded.
    conn.execute.assert_called()
@pytest.mark.asyncio
async def test_update_review_published_cannot_become_draft():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="user-1",
        is_draft=False,
        scheduled_for=None
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest(
        is_draft=True
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert "cannot be turned back into a draft" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_published_cannot_publish_again():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="user-1",
        is_draft=False,
        scheduled_for=None
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest(
        publish_now=True
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert "already published" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_published_cannot_be_scheduled():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="user-1",
        is_draft=False,
        scheduled_for=None,
        content=(
            "This published critic review contains enough words "
            "to satisfy the critic validation rules."
        )
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Critic",
        "email": "critic@example.com",
        "roles": ["critic"],
        "is_verified": True,
        "publication": "Film Daily",
    }

    future_time = datetime.now(timezone.utc) + timedelta(minutes=10)

    body = UpdateReviewRequest(scheduled_for=future_time)

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert "Only a draft or scheduled review can be scheduled" in exc.value.detail
@pytest.mark.asyncio
async def test_update_review_draft_cannot_be_scheduled():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="user-1",
        is_draft=True,
        content=(
            "This draft critic review contains enough words "
            "to satisfy the critic validation rules."
        )
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=review)
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Critic",
        "email": "critic@example.com",
        "roles": ["admin"],
        "is_verified": True,
        "publication": "Film Daily",
    }

    future_time = datetime.now(timezone.utc) + timedelta(minutes=10)

    body = UpdateReviewRequest(
        is_draft=True,
        scheduled_for=future_time
    )

    with pytest.raises(HTTPException) as exc:
        await update_review(review_id, body, current_user, conn)

    assert exc.value.status_code == 400
    assert exc.value.detail == "A draft cannot be scheduled"
@pytest.mark.asyncio
async def test_update_review_without_content_change_does_not_create_version():
    review_id = uuid.uuid4()

    review = make_update_review_row(
        user_id="user-1",
        is_draft=True,
        version=3
    )

    updated = make_updated_review_row(
        review,
        version=3
    )

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[review, updated]
    )
    conn.execute = AsyncMock()

    current_user = {
        "id": "user-1",
        "name": "Customer",
        "email": "customer@example.com",
        "roles": ["customer"],
    }

    body = UpdateReviewRequest()

    result = await update_review(
        review_id,
        body,
        current_user,
        conn
    )

    assert result.version == 3

    # No historical version INSERT should happen.
    conn.execute.assert_not_called()

@pytest.mark.asyncio
async def test_report_review_not_found():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock()

    body = ReportCreate(
        reason="spam",
        details="This looks like spam.",
    )

    with pytest.raises(HTTPException) as exc:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": "user-2"},
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Review not found"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_report_review_private_review_not_found():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": "user-1",
            "is_public": False,
        }
    )
    conn.execute = AsyncMock()

    body = ReportCreate(
        reason="abusive",
        details="Abusive content.",
    )

    with pytest.raises(HTTPException) as exc:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": "user-2"},
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Review not found"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_report_review_cannot_report_own_review():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": "user-1",
            "is_public": True,
        }
    )
    conn.execute = AsyncMock()

    body = ReportCreate(
        reason="spam",
        details="My own review.",
    )

    with pytest.raises(HTTPException) as exc:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": "user-1"},
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "You cannot report your own review"
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_report_review_success():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": "user-1",
            "is_public": True,
        }
    )
    conn.execute = AsyncMock(return_value="INSERT 0 1")

    body = ReportCreate(
        reason="spam",
        details="   This review appears to be spam.   ",
    )

    result = await report_review(
        review_id=review_id,
        body=body,
        current_user={"id": "user-2"},
        conn=conn,
    )

    assert result == {"reported": True}

    conn.execute.assert_awaited_once()
    args = conn.execute.await_args.args

    assert args[1] == review_id
    assert args[2] == "user-2"
    assert args[3] == "spam"
    assert args[4] == "This review appears to be spam."


@pytest.mark.asyncio
async def test_report_review_without_details():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": "user-1",
            "is_public": True,
        }
    )
    conn.execute = AsyncMock(return_value="INSERT 0 1")

    body = ReportCreate(reason="spoiler")

    result = await report_review(
        review_id=review_id,
        body=body,
        current_user={"id": "user-2"},
        conn=conn,
    )

    assert result == {"reported": True}

    args = conn.execute.await_args.args
    assert args[4] is None
@pytest.mark.asyncio
async def test_report_review_duplicate_report():
    review_id = uuid.uuid4()

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "user_id": "user-1",
            "is_public": True,
        }
    )
    conn.execute = AsyncMock(
        side_effect=asyncpg.UniqueViolationError("duplicate")
    )

    body = ReportCreate(
        reason="off_topic",
        details="This is off topic.",
    )

    with pytest.raises(HTTPException) as exc:
        await report_review(
            review_id=review_id,
            body=body,
            current_user={"id": "user-2"},
            conn=conn,
        )

    assert exc.value.status_code == 409
    assert exc.value.detail == "You have already reported this review"