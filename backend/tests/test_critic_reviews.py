import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException

from routers.reviews import (
    submit_review,
    get_critic_profile,
    get_critic_analytics,
    record_review_view,
    record_review_share,
    get_top_rated_by_critics,
    create_critic_list,
    update_critic_list,
    set_critic_list_items,
    get_critic_list_detail,
)
from schemas.reviews import (
    CreateReviewRequest,
    CriticListCreate,
    CriticListUpdate,
    CriticListItemCreate,
)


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
        await submit_review(body=req, current_user=user, conn=conn)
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
        await submit_review(body=req, current_user=user, conn=conn)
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
        await submit_review(body=req, current_user=user, conn=conn)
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
        await submit_review(body=req, current_user=critic, conn=conn)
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
        await submit_review(body=req, current_user=critic, conn=conn)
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

    res = await submit_review(body=req, current_user=critic, conn=conn)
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
async def test_critic_rating_scale_out_of_5_normalizes():
    conn = _conn()
    event_id = uuid.uuid4()
    critic = _user("critic")
    rev_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    conn.fetchrow.side_effect = [
        {"id": event_id},
        None,
        {
            "id": rev_id,
            "event_id": str(event_id),
            "user_id": critic["id"],
            "rating": 9.0,
            "rating_scale": "out_of_5",
            "display_rating": 4.5,
            "headline": "Sharp and gripping",
            "content": "A focused thriller with standout lead performances and crisp pacing.",
            "sections_json": None,
            "media_url": None,
            "is_spoiler": False,
            "is_draft": False,
            "scheduled_for": None,
            "version": 1,
            "published_at": now,
            "updated_at": now,
        },
    ]

    req = CreateReviewRequest(
        event_id=event_id,
        rating_scale="out_of_5",
        display_rating=4.5,
        headline="Sharp and gripping",
        content="A focused thriller with standout lead performances and crisp pacing.",
    )
    assert req.rating == 9.0
    assert req.display_rating == 4.5

    res = await submit_review(body=req, current_user=critic, conn=conn)
    assert res.rating == 9.0
    assert res.rating_scale == "out_of_5"
    assert res.display_rating == 4.5


@pytest.mark.asyncio
async def test_critic_rating_scale_percentage_normalizes():
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating_scale="percentage",
        display_rating=85,
        headline="Impressive spectacle",
        content="Great visuals and an unforgettable score throughout the runtime.",
    )
    assert req.rating == 8.5
    assert req.display_rating == 85.0


@pytest.mark.asyncio
async def test_regular_user_cannot_use_custom_rating_scale():
    conn = _conn()
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}
    user = _user("customer")
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating_scale="out_of_5",
        display_rating=4.0,
        headline="Loved this show",
        content="Really enjoyed the show from beginning to end with friends.",
    )
    with pytest.raises(HTTPException) as exc:
        await submit_review(body=req, current_user=user, conn=conn)
    assert exc.value.status_code == 403
    assert "custom rating scale" in exc.value.detail


def test_invalid_rating_for_scale_rejected():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        CreateReviewRequest(
            event_id=uuid.uuid4(),
            rating_scale="out_of_5",
            display_rating=6.0,
            headline="Too high",
            content="This rating exceeds five stars on the five star scale.",
        )


@pytest.mark.asyncio
async def test_critic_analytics_requires_critic_role():
    conn = _conn()
    customer = _user("customer")
    with pytest.raises(HTTPException) as exc:
        await get_critic_analytics(current_user=customer, conn=conn)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_critic_analytics_aggregates_engagement():
    conn = _conn()
    critic = _user("critic")
    now = datetime.now(timezone.utc)
    conn.fetch.return_value = [
        {
            "id": uuid.uuid4(),
            "event_id": uuid.uuid4(),
            "event_title": "Dune Part Two",
            "headline": "Monumental sci-fi",
            "rating": 9.0,
            "rating_scale": "out_of_5",
            "display_rating": 4.5,
            "is_draft": False,
            "scheduled_for": None,
            "published_at": now,
            "views_count": 120,
            "shares_count": 15,
            "upvotes_count": 34,
            "comments_count": 8,
        },
        {
            "id": uuid.uuid4(),
            "event_id": uuid.uuid4(),
            "event_title": "Upcoming Indie",
            "headline": "Draft notes",
            "rating": 7.0,
            "rating_scale": "out_of_10",
            "display_rating": 7.0,
            "is_draft": True,
            "scheduled_for": None,
            "published_at": now,
            "views_count": 0,
            "shares_count": 0,
            "upvotes_count": 0,
            "comments_count": 0,
        },
    ]

    res = await get_critic_analytics(current_user=critic, conn=conn)
    assert res.total_reviews == 2
    assert res.published_count == 1
    assert res.draft_count == 1
    assert res.total_views == 120
    assert res.total_upvotes == 34
    assert res.total_shares == 15
    assert res.total_comments == 8
    assert res.average_rating == 8.0


@pytest.mark.asyncio
async def test_record_view_and_share_counters():
    conn = _conn()
    rid = uuid.uuid4()
    conn.fetchrow.side_effect = [{"views_count": 11}, {"shares_count": 4}]
    view_res = await record_review_view(review_id=rid, conn=conn)
    share_res = await record_review_share(review_id=rid, conn=conn)
    assert view_res == {"views_count": 11}
    assert share_res == {"shares_count": 4}


@pytest.mark.asyncio
async def test_top_rated_by_critics_returns_ranked_events():
    conn = _conn()
    ev1 = uuid.uuid4()
    ev2 = uuid.uuid4()
    conn.fetch.return_value = [
        {
            "event_id": ev1,
            "event_title": "Oppenheimer",
            "event_poster": "https://example.com/opp.jpg",
            "average_critic_score": 9.4,
            "total_critic_reviews": 5,
            "fresh_reviews": 5,
        },
        {
            "event_id": ev2,
            "event_title": "Past Lives",
            "event_poster": None,
            "average_critic_score": 8.8,
            "total_critic_reviews": 4,
            "fresh_reviews": 3,
        },
    ]

    res = await get_top_rated_by_critics(limit=20, conn=conn)
    assert len(res) == 2
    assert res[0].event_title == "Oppenheimer"
    assert res[0].average_critic_score == 9.4
    assert res[0].critic_fresh_percentage == 100
    assert res[1].critic_fresh_percentage == 75


@pytest.mark.asyncio
async def test_create_critic_list_requires_critic_role():
    conn = _conn()
    customer = _user("customer")
    body = CriticListCreate(title="My Top 5 Movies", description="Great picks")
    with pytest.raises(HTTPException) as exc:
        await create_critic_list(body=body, current_user=customer, conn=conn)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_create_and_publish_critic_list():
    conn = _conn()
    critic = _user("critic")
    list_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    conn.fetchrow.return_value = {
        "id": list_id,
        "user_id": critic["id"],
        "title": "Top Sci-Fi 2026",
        "description": "Essential genre entries.",
        "is_published": False,
        "published_at": None,
        "created_at": now,
        "updated_at": now,
    }

    created = await create_critic_list(
        body=CriticListCreate(title="Top Sci-Fi 2026", description="Essential genre entries."),
        current_user=critic,
        conn=conn,
    )
    assert created.id == str(list_id)
    assert created.is_published is False
    assert created.author_name == critic["name"]

    # Now publish it
    conn.fetchrow.side_effect = [
        {
            "id": list_id,
            "user_id": critic["id"],
            "title": "Top Sci-Fi 2026",
            "description": "Essential genre entries.",
            "is_published": False,
            "published_at": None,
        },
        {
            "id": list_id,
            "user_id": critic["id"],
            "title": "Top Sci-Fi 2026",
            "description": "Essential genre entries.",
            "is_published": True,
            "published_at": now,
            "created_at": now,
            "updated_at": now,
            "author_name": critic["name"],
            "author_publication": critic["publication"],
        },
    ]
    conn.fetch.return_value = []

    updated = await update_critic_list(
        list_id=list_id,
        body=CriticListUpdate(is_published=True),
        current_user=critic,
        conn=conn,
    )
    assert updated.is_published is True
    assert updated.published_at == now


@pytest.mark.asyncio
async def test_set_critic_list_items_rejects_duplicates():
    conn = _conn()
    critic = _user("critic")
    list_id = uuid.uuid4()
    ev1 = uuid.uuid4()
    ev2 = uuid.uuid4()

    conn.fetchrow.return_value = {"id": list_id, "user_id": critic["id"]}
    # Duplicate rank
    with pytest.raises(HTTPException) as exc:
        await set_critic_list_items(
            list_id=list_id,
            items=[
                CriticListItemCreate(event_id=ev1, rank=1),
                CriticListItemCreate(event_id=ev2, rank=1),
            ],
            current_user=critic,
            conn=conn,
        )
    assert exc.value.status_code == 400
    assert "Duplicate rank" in exc.value.detail

    # Duplicate event
    with pytest.raises(HTTPException) as exc2:
        await set_critic_list_items(
            list_id=list_id,
            items=[
                CriticListItemCreate(event_id=ev1, rank=1),
                CriticListItemCreate(event_id=ev1, rank=2),
            ],
            current_user=critic,
            conn=conn,
        )
    assert exc2.value.status_code == 400
    assert "Duplicate show/event" in exc2.value.detail


@pytest.mark.asyncio
async def test_set_critic_list_items_and_private_detail_visibility():
    conn = _conn()
    critic = _user("critic")
    other_user = _user("customer")
    list_id = uuid.uuid4()
    ev1 = uuid.uuid4()
    now = datetime.now(timezone.utc)

    conn.fetchrow.side_effect = [
        {"id": list_id, "user_id": critic["id"]},
        {
            "id": list_id,
            "user_id": critic["id"],
            "title": "Hidden Draft List",
            "description": None,
            "is_published": False,
            "published_at": None,
            "created_at": now,
            "updated_at": now,
            "author_name": critic["name"],
            "author_publication": critic["publication"],
        },
    ]
    conn.fetch.side_effect = [
        [{"id": ev1}],  # event check
        [               # _fetch_critic_list_out items query
            {
                "id": uuid.uuid4(),
                "event_id": ev1,
                "rank": 1,
                "commentary": "Unmissable.",
                "event_title": "Dune Part Two",
                "event_poster": None,
            }
        ],
    ]

    updated = await set_critic_list_items(
        list_id=list_id,
        items=[CriticListItemCreate(event_id=ev1, rank=1, commentary="Unmissable.")],
        current_user=critic,
        conn=conn,
    )
    assert len(updated.items) == 1
    assert updated.items[0].rank == 1
    assert updated.items[0].event_title == "Dune Part Two"

    # Non-owner cannot view unpublished draft list
    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = {
        "id": list_id,
        "user_id": critic["id"],
        "title": "Hidden Draft List",
        "description": None,
        "is_published": False,
        "published_at": None,
        "created_at": now,
        "updated_at": now,
        "author_name": critic["name"],
        "author_publication": critic["publication"],
    }
    with pytest.raises(HTTPException) as exc:
        await get_critic_list_detail(list_id=list_id, current_user=other_user, conn=conn)
    assert exc.value.status_code == 404
