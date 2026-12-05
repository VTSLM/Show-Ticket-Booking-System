"""
Bulk backend coverage completion batch.

Targets the largest remaining gaps from the current coverage report:
- routers.reviews
- routers.organizer_admin
- routers.organizer_verification
- routers.cancellations
- main

These tests are intentionally additive and use direct async endpoint calls with
mocked database/services so they do not require a live database.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from models.verification import BusinessType, DocumentType, VerificationStatus
from routers import cancellations, organizer_admin, organizer_verification, reviews
from routers.cancellations import RetryRefundRequest
from routers.organizer_admin import (
    AccountActionRequest,
    VerificationDecisionRequest,
)
from routers.organizer_verification import ApplicationDraftRequest
from routers.reviews import (
    CommentCreate,
    CriticListCreate,
    CriticListItemCreate,
    CriticListUpdate,
    ReportCreate,
    ReportResolve,
    UpdateReviewRequest,
)


def _tx():
    @asynccontextmanager
    async def transaction():
        yield

    return transaction


def _conn():
    conn = AsyncMock()
    conn.transaction = _tx()
    return conn


def _user(role="customer", uid=None):
    return {
        "id": uid or uuid.uuid4(),
        "name": f"User {role}",
        "email": f"{role}@ticketflow.test",
        "roles": [role],
        "is_verified": role == "critic",
        "publication": "Screen Daily" if role == "critic" else None,
        "avatar_url": "https://cdn.example/avatar.png",
        "bio": "Critic bio" if role == "critic" else None,
    }


# ============================================================================
# REVIEWS
# ============================================================================


@pytest.mark.asyncio
async def test_reviews_critic_analytics_scheduled_and_naive_datetime():
    conn = _conn()
    now = datetime.now(timezone.utc)
    conn.fetch.return_value = [
        {
            "id": uuid.uuid4(),
            "event_id": uuid.uuid4(),
            "event_title": "Future Film",
            "headline": "Strong",
            "rating": 8.0,
            "rating_scale": "out_of_10",
            "display_rating": 8.0,
            "is_draft": False,
            "scheduled_for": (now + timedelta(hours=2)).replace(tzinfo=None),
            "published_at": now,
            "views_count": 5,
            "upvotes_count": 2,
            "shares_count": 1,
            "comments_count": 3,
        }
    ]
    out = await reviews.get_critic_analytics(current_user=_user("critic"), conn=conn)
    assert out.scheduled_count == 1
    assert out.published_count == 0
    assert out.total_views == 5
    assert out.average_rating == 8.0


@pytest.mark.asyncio
async def test_reviews_list_events_for_critic_lists_formats_rows():
    conn = _conn()
    eid = uuid.uuid4()
    conn.fetch.return_value = [
        {
            "id": eid,
            "title": "Movie",
            "poster_url": None,
            "genre": "Sci-Fi",
            "event_type": "movie",
        }
    ]
    out = await reviews.list_events_for_critic_lists(conn=conn)
    assert out == [
        {
            "id": str(eid),
            "title": "Movie",
            "poster_url": None,
            "genre": "Sci-Fi",
            "event_type": "movie",
        }
    ]


@pytest.mark.asyncio
async def test_reviews_critic_lists_mine_requires_approved_critic():
    conn = _conn()
    with pytest.raises(HTTPException) as exc:
        await reviews.get_critic_lists(mine=True, current_user=_user("customer"), conn=conn)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_reviews_critic_lists_public_and_mine_paths():
    conn = _conn()
    critic = _user("critic")
    row = {
        "id": uuid.uuid4(),
        "user_id": critic["id"],
        "title": "Top Films",
        "description": "Best picks",
        "is_published": True,
        "published_at": datetime.now(timezone.utc),
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "author_name": critic["name"],
        "author_publication": critic["publication"],
    }
    with patch.object(reviews, "_fetch_critic_list_out", AsyncMock(return_value={"id": str(row["id"])})):
        conn.fetch.return_value = [row]
        public = await reviews.get_critic_lists(mine=False, current_user=None, conn=conn)
        assert public == [{"id": str(row["id"])}]

        mine = await reviews.get_critic_lists(mine=True, current_user=critic, conn=conn)
        assert mine == [{"id": str(row["id"])}]


@pytest.mark.asyncio
async def test_reviews_critic_list_detail_not_found_and_private_visibility():
    conn = _conn()
    lid = uuid.uuid4()

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await reviews.get_critic_list_detail(list_id=lid, current_user=None, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {
        "id": lid,
        "user_id": uuid.uuid4(),
        "is_published": False,
    }
    with pytest.raises(HTTPException) as exc2:
        await reviews.get_critic_list_detail(list_id=lid, current_user=_user("customer"), conn=conn)
    assert exc2.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_create_critic_list_short_title_and_happy_path():
    conn = _conn()
    critic = _user("critic")

    with pytest.raises(HTTPException) as exc:
        await reviews.create_critic_list(
            body=CriticListCreate(title="ab "),
            current_user=critic,
            conn=conn,
        )
    assert exc.value.status_code == 400

    lid = uuid.uuid4()
    now = datetime.now(timezone.utc)
    conn.fetchrow.return_value = {
        "id": lid,
        "user_id": critic["id"],
        "title": "Top Films",
        "description": None,
        "is_published": False,
        "published_at": None,
        "created_at": now,
        "updated_at": now,
        "author_name": critic["name"],
        "author_publication": critic["publication"],
    }
    conn.fetch.return_value = []
    with patch.object(
        reviews,
        "_fetch_critic_list_out",
        AsyncMock(
            return_value={
                "id": str(lid),
                "title": "Top Films",
            }
        ),
    ):
        out = await reviews.create_critic_list(
            body=CriticListCreate(title="Top Films"),
            current_user=critic,
            conn=conn,
        )
    assert str(out.id) == str(lid)


@pytest.mark.asyncio
async def test_reviews_update_critic_list_authorization_and_not_found():
    conn = _conn()
    lid = uuid.uuid4()
    customer = _user("customer")
    with pytest.raises(HTTPException) as exc:
        await reviews.update_critic_list(
            list_id=lid,
            body=CriticListUpdate(title="New title"),
            current_user=customer,
            conn=conn,
        )
    assert exc.value.status_code == 403

    critic = _user("critic")
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc2:
        await reviews.update_critic_list(
            list_id=lid,
            body=CriticListUpdate(title="New title"),
            current_user=critic,
            conn=conn,
        )
    assert exc2.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_delete_critic_list_missing_and_unauthorized():
    conn = _conn()
    lid = uuid.uuid4()
    critic = _user("critic")

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await reviews.delete_critic_list(list_id=lid, current_user=critic, conn=conn)
    assert exc.value.status_code == 404

    other = _user("critic")
    conn.fetchrow.return_value = {"id": lid, "user_id": other["id"]}
    with pytest.raises(HTTPException) as exc2:
        await reviews.delete_critic_list(list_id=lid, current_user=critic, conn=conn)
    assert exc2.value.status_code == 403


@pytest.mark.asyncio
async def test_reviews_set_critic_list_items_missing_event():
    conn = _conn()
    critic = _user("critic")
    lid = uuid.uuid4()
    eid = uuid.uuid4()

    conn.fetchrow.return_value = {"id": lid, "user_id": critic["id"]}
    conn.fetch.return_value = []
    with pytest.raises(HTTPException) as exc:
        await reviews.set_critic_list_items(
            list_id=lid,
            items=[CriticListItemCreate(event_id=eid, rank=1)],
            current_user=critic,
            conn=conn,
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_update_review_customer_restrictions():
    conn = _conn()
    rid = uuid.uuid4()
    user = _user("customer")
    existing = {
        "id": rid,
        "user_id": user["id"],
        "rating": 7.0,
        "rating_scale": "out_of_10",
        "display_rating": 7.0,
        "headline": "Good",
        "content": "This is a sufficiently long review body.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": True,
        "scheduled_for": None,
        "published_at": None,
        "updated_at": datetime.now(timezone.utc),
        "version": 1,
        "is_scheduled": False,
    }
    conn.fetchrow.return_value = existing

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(rating_scale="out_of_5"),
            current_user=user,
            conn=conn,
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(sections={"Story": "Good"}),
            current_user=user,
            conn=conn,
        )
    assert exc2.value.status_code == 403

    with pytest.raises(HTTPException) as exc3:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(media_url="https://example.com/a.mp4"),
            current_user=user,
            conn=conn,
        )
    assert exc3.value.status_code == 403

    with pytest.raises(HTTPException) as exc4:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(scheduled_for=datetime.now(timezone.utc) + timedelta(days=1)),
            current_user=user,
            conn=conn,
        )
    assert exc4.value.status_code == 403


@pytest.mark.asyncio
async def test_reviews_update_review_critic_validation_branches():
    conn = _conn()
    rid = uuid.uuid4()
    critic = _user("critic")
    existing = {
        "id": rid,
        "user_id": critic["id"],
        "rating": 7.0,
        "rating_scale": "out_of_10",
        "display_rating": 7.0,
        "headline": "Good",
        "content": "word " * 20,
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": True,
        "scheduled_for": None,
        "published_at": None,
        "updated_at": datetime.now(timezone.utc),
        "version": 1,
        "is_scheduled": False,
    }
    conn.fetchrow.return_value = existing

    with pytest.raises(HTTPException) as exc:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(content="short text"),
            current_user=critic,
            conn=conn,
        )
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc2:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(media_url="ftp://bad.example/a"),
            current_user=critic,
            conn=conn,
        )
    assert exc2.value.status_code == 400

    with pytest.raises(HTTPException) as exc3:
        await reviews.update_review(
            review_id=rid,
            body=UpdateReviewRequest(is_draft=True, scheduled_for=datetime.now(timezone.utc) + timedelta(days=1)),
            current_user=critic,
            conn=conn,
        )
    assert exc3.value.status_code == 400


@pytest.mark.asyncio
async def test_reviews_view_share_and_upvote_missing_review():
    conn = _conn()
    rid = uuid.uuid4()

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await reviews.record_review_view(review_id=rid, conn=conn)
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException) as exc2:
        await reviews.record_review_share(review_id=rid, conn=conn)
    assert exc2.value.status_code == 404

    conn.fetchval.return_value = False
    with pytest.raises(HTTPException) as exc3:
        await reviews.toggle_upvote(review_id=rid, current_user=_user(), conn=conn)
    assert exc3.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_versions_visibility_and_revert_errors():
    conn = _conn()
    rid = uuid.uuid4()
    vid = uuid.uuid4()
    user = _user("customer")

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await reviews.list_review_versions(review_id=rid, current_user=None, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"user_id": uuid.uuid4(), "is_public": False}
    with pytest.raises(HTTPException) as exc2:
        await reviews.list_review_versions(review_id=rid, current_user=user, conn=conn)
    assert exc2.value.status_code == 404

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc3:
        await reviews.revert_review_version(review_id=rid, version_id=vid, current_user=user, conn=conn)
    assert exc3.value.status_code == 404

    conn.fetchrow.return_value = {
        "id": rid,
        "user_id": uuid.uuid4(),
        "version": 1,
    }
    with pytest.raises(HTTPException) as exc4:
        await reviews.revert_review_version(review_id=rid, version_id=vid, current_user=user, conn=conn)
    assert exc4.value.status_code == 403

    conn.fetchrow.return_value = {
        "id": rid,
        "user_id": user["id"],
        "version": 1,
    }
    conn.fetchrow.side_effect = [
        {"id": rid, "user_id": user["id"], "version": 1},
        None,
    ]
    with pytest.raises(HTTPException) as exc5:
        await reviews.revert_review_version(review_id=rid, version_id=vid, current_user=user, conn=conn)
    assert exc5.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_comment_and_report_error_branches():
    conn = _conn()
    rid = uuid.uuid4()
    cid = uuid.uuid4()
    user = _user()

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await reviews.post_comment(
            review_id=rid,
            body=CommentCreate(content="Hello"),
            current_user=user,
            conn=conn,
        )
    assert exc.value.status_code == 404

    conn.fetchrow.side_effect = [
        {"id": rid, "user_id": uuid.uuid4(), "is_public": True},
        None,
    ]
    with pytest.raises(HTTPException) as exc2:
        await reviews.post_comment(
            review_id=rid,
            body=CommentCreate(content="Reply", parent_comment_id=cid),
            current_user=user,
            conn=conn,
        )
    assert exc2.value.status_code == 404

    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc3:
        await reviews.report_review(
            review_id=rid,
            body=ReportCreate(reason="spam"),
            current_user=user,
            conn=conn,
        )
    assert exc3.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_reports_resolution_zero_and_profile_errors():
    conn = _conn()
    rid = uuid.uuid4()
    mod = _user("manager")

    conn.execute.return_value = "UPDATE 0"
    with pytest.raises(HTTPException) as exc:
        await reviews.resolve_review_reports(
            review_id=rid,
            body=ReportResolve(status="reviewed"),
            moderator=mod,
            conn=conn,
        )
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc2:
        await reviews.get_critic_profile(critic_id=uuid.uuid4(), conn=conn)
    assert exc2.value.status_code == 404

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "name": "User",
        "email": "user@example.com",
        "publication": None,
        "avatar_url": None,
        "bio": None,
        "roles": ["customer"],
    }
    with pytest.raises(HTTPException) as exc3:
        await reviews.get_critic_profile(critic_id=uuid.uuid4(), conn=conn)
    assert exc3.value.status_code == 404


@pytest.mark.asyncio
async def test_reviews_critic_profile_invalid_sections_json():
    conn = _conn()
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    now = datetime.now(timezone.utc)
    conn.fetchrow.return_value = {
        "id": cid,
        "name": "Critic",
        "email": "critic@example.com",
        "publication": "Daily",
        "avatar_url": None,
        "bio": "Bio",
        "roles": ["critic"],
    }
    conn.fetch.return_value = [
        {
            "id": rid,
            "event_id": uuid.uuid4(),
            "rating": 8.0,
            "rating_scale": "out_of_10",
            "display_rating": 8.0,
            "headline": "Good",
            "content": "Review body",
            "sections_json": "{bad-json",
            "media_url": None,
            "is_spoiler": False,
            "version": 1,
            "published_at": now,
            "updated_at": now,
            "event_title": "Film",
            "event_poster": None,
            "event_genre": "Drama",
            "upvotes_count": 2,
        }
    ]
    out = await reviews.get_critic_profile(critic_id=cid, conn=conn)
    assert out.total_reviews == 1
    assert out.reviews[0]["sections"] is None


# ============================================================================
# ORGANIZER ADMIN
# ============================================================================


@pytest.mark.asyncio
async def test_organizer_admin_workspace_not_found():
    conn = _conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await organizer_admin.get_organizer_review_workspace(
            organizer_id=uuid.uuid4(),
            current_admin=_user("admin"),
            conn=conn,
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_organizer_admin_workspace_full_branch():
    conn = _conn()
    oid = uuid.uuid4()
    uid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    profile = {
        "id": oid,
        "user_id": uid,
        "legal_name": "Acme Events",
        "business_type": "COMPANY",
        "state": "Gujarat",
        "pan_masked": "ABCDE1234F",
        "gstin_masked": "24ABCDE1234F1Z5",
        "reviewer_id": None,
        "created_at": now,
        "updated_at": now,
        "claimed_at": None,
        "claim_expires_at": None,
    }
    bank = {
        "id": uuid.uuid4(),
        "holder_name": "Acme",
        "ifsc": "HDFC0001234",
        "account_masked": "******9012",
        "account_hash": "hash",
        "verified": False,
        "created_at": now,
        "updated_at": now,
    }
    doc = {
        "id": uuid.uuid4(),
        "case_id": oid,
        "uploaded_by": uid,
        "reviewed_by": None,
        "valid_to": None,
        "uploaded_at": now,
        "reviewed_at": None,
        "doc_type": "PAN",
        "review_status": "PENDING",
    }

    conn.fetchrow.side_effect = [profile, bank]
    conn.fetch.return_value = [doc]

    with (
        patch.object(
            organizer_admin,
            "verify_mock_bank_account",
            return_value={"verified": True, "status": "VERIFIED"},
        ),
        patch.object(
            organizer_admin,
            "get_view_url",
            new=AsyncMock(return_value={"signed_url": "https://signed.example/doc", "expires_at": "tomorrow"}),
        ),
        patch.object(
            organizer_admin,
            "check_duplicate_collisions",
            new=AsyncMock(return_value=[]),
        ),
        patch.object(
            organizer_admin,
            "assess_organizer_risk",
            return_value={"score": 0, "risk_level": "LOW"},
        ),
    ):
        out = await organizer_admin.get_organizer_review_workspace(
            organizer_id=oid,
            current_admin=_user("admin"),
            conn=conn,
        )

    assert out["organizer"]["id"] == str(oid)
    assert out["bank_account"]["id"] == str(bank["id"])
    assert out["documents"][0]["view_url"].startswith("https://signed")
    assert out["bank_verification"]["verified"] is True


@pytest.mark.asyncio
async def test_organizer_admin_make_decision_validation_and_missing():
    conn = _conn()
    oid = uuid.uuid4()
    admin = _user("admin")

    bad = MagicMock()
    bad.decision = "INVALID"
    bad.rejection_reason = None
    bad.comments = None
    with pytest.raises(HTTPException) as exc:
        await organizer_admin.make_verification_decision(
            organizer_id=oid,
            payload=bad,
            current_admin=admin,
            conn=conn,
        )
    assert exc.value.status_code == 400

    payload = VerificationDecisionRequest(
        decision=VerificationStatus.APPROVED,
        comments="Approved",
    )
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc2:
        await organizer_admin.make_verification_decision(
            organizer_id=oid,
            payload=payload,
            current_admin=admin,
            conn=conn,
        )
    assert exc2.value.status_code == 404


@pytest.mark.asyncio
async def test_organizer_admin_make_decision_rejected_and_changes_requested():
    conn = _conn()
    oid = uuid.uuid4()
    uid = uuid.uuid4()
    admin = _user("admin")

    profile = {
        "id": oid,
        "user_id": uid,
        "legal_name": "Acme",
        "verification_status": "SUBMITTED",
        "trust_tier": "TIER_1",
    }

    for decision, kwargs, expected in [
        (
            VerificationStatus.REJECTED,
            {"rejection_reason": "Insufficient evidence", "comments": "Please resubmit"},
            "REJECTED",
        ),
        (
            VerificationStatus.CHANGES_REQUESTED,
            {"comments": "Upload clearer documents"},
            "CHANGES_REQUESTED",
        ),
    ]:
        conn.fetchrow.return_value = profile
        payload = VerificationDecisionRequest(decision=decision, **kwargs)
        out = await organizer_admin.make_verification_decision(
            organizer_id=oid,
            payload=payload,
            current_admin=admin,
            conn=conn,
        )
        assert out["new_status"] == expected


@pytest.mark.asyncio
async def test_organizer_admin_decision_invalid_state():
    conn = _conn()
    oid = uuid.uuid4()
    admin = _user("admin")
    conn.fetchrow.return_value = {
        "id": oid,
        "user_id": uuid.uuid4(),
        "legal_name": "Acme",
        "verification_status": "APPROVED",
        "trust_tier": "TIER_1",
    }
    payload = VerificationDecisionRequest(decision=VerificationStatus.APPROVED)
    with pytest.raises(HTTPException) as exc:
        await organizer_admin.make_verification_decision(
            organizer_id=oid,
            payload=payload,
            current_admin=admin,
            conn=conn,
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_organizer_admin_list_suspend_reactivate():
    conn = _conn()
    oid = uuid.uuid4()
    uid = uuid.uuid4()
    admin = _user("admin")
    now = datetime.now(timezone.utc)

    conn.fetchval.side_effect = [1]
    conn.fetch.return_value = [
        {
            "id": oid,
            "user_id": uid,
            "legal_name": "Acme",
            "business_type": "COMPANY",
            "state": "Gujarat",
            "created_at": now,
            "updated_at": now,
        }
    ]
    out = await organizer_admin.list_organizers(
        q="Acme",
        status="submitted",
        tier="tier_1",
        limit=10,
        offset=0,
        current_admin=admin,
        conn=conn,
    )
    assert out["total"] == 1
    assert out["organizers"][0]["id"] == str(oid)

    conn.fetchrow.side_effect = [
        {
            "id": oid,
            "user_id": uid,
            "legal_name": "Acme",
            "verification_status": "APPROVED",
        },
        {
            "id": oid,
            "legal_name": "Acme",
            "verification_status": "SUSPENDED",
            "suspension_reason": "Policy breach",
            "updated_at": now,
        },
    ]
    suspended = await organizer_admin.suspend_organizer(
        organizer_id=oid,
        payload=AccountActionRequest(reason="Policy breach"),
        current_admin=admin,
        conn=conn,
    )
    assert suspended["status"] == "SUSPENDED"

    conn.fetchrow.side_effect = [
        {
            "id": oid,
            "user_id": uid,
            "legal_name": "Acme",
            "verification_status": "SUSPENDED",
        },
        {
            "id": oid,
            "legal_name": "Acme",
            "verification_status": "APPROVED",
            "updated_at": now,
        },
    ]
    reactivated = await organizer_admin.reactivate_organizer(
        organizer_id=oid,
        payload=AccountActionRequest(reason="Issue resolved"),
        current_admin=admin,
        conn=conn,
    )
    assert reactivated["status"] == "APPROVED"


@pytest.mark.asyncio
async def test_organizer_admin_suspend_reactivate_errors():
    conn = _conn()
    oid = uuid.uuid4()
    admin = _user("admin")

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await organizer_admin.suspend_organizer(
            organizer_id=oid,
            payload=AccountActionRequest(reason="Enough reason"),
            current_admin=admin,
            conn=conn,
        )
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {
        "id": oid,
        "user_id": uuid.uuid4(),
        "legal_name": "Acme",
        "verification_status": "SUSPENDED",
    }
    with pytest.raises(HTTPException) as exc2:
        await organizer_admin.suspend_organizer(
            organizer_id=oid,
            payload=AccountActionRequest(reason="Enough reason"),
            current_admin=admin,
            conn=conn,
        )
    assert exc2.value.status_code == 400

    conn.fetchrow.return_value = {
        "id": oid,
        "user_id": uuid.uuid4(),
        "legal_name": "Acme",
        "verification_status": "APPROVED",
    }
    with pytest.raises(HTTPException) as exc3:
        await organizer_admin.reactivate_organizer(
            organizer_id=oid,
            payload=AccountActionRequest(reason="Enough reason"),
            current_admin=admin,
            conn=conn,
        )
    assert exc3.value.status_code == 400


# ============================================================================
# ORGANIZER VERIFICATION
# ============================================================================


@pytest.mark.asyncio
async def test_organizer_verification_get_applications_formats_bank_and_docs():
    conn = _conn()
    oid = uuid.uuid4()
    uid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    conn.fetch.return_value = [
        {
            "id": oid,
            "user_id": uid,
            "legal_name": "Acme",
            "business_type": "COMPANY",
            "state": "Gujarat",
            "pan_masked": "ABCDE1234F",
            "gstin_masked": "24ABCDE1234F1Z5",
            "verification_status": "DRAFT",
            "trust_tier": "TIER_1",
            "created_at": now,
            "updated_at": now,
        }
    ]
    conn.fetchrow.side_effect = [
        {
            "id": uuid.uuid4(),
            "holder_name": "Acme",
            "ifsc": "HDFC0001234",
            "account_masked": "******9012",
            "verified": True,
            "created_at": now,
        }
    ]
    conn.fetch.side_effect = [
        conn.fetch.return_value,
    ]
    # Rebuild side effects explicitly: profiles fetch, then document fetch.
    conn.fetch.side_effect = [
        [
            {
                "id": oid,
                "user_id": uid,
                "legal_name": "Acme",
                "business_type": "COMPANY",
                "state": "Gujarat",
                "pan_masked": "ABCDE1234F",
                "gstin_masked": "24ABCDE1234F1Z5",
                "verification_status": "DRAFT",
                "trust_tier": "TIER_1",
                "created_at": now,
                "updated_at": now,
            }
        ],
        [
            {
                "id": uuid.uuid4(),
                "case_id": oid,
                "case_type": "ORGANIZER",
                "doc_type": "PAN",
                "version": 1,
                "doc_number_masked": "ABCDE****F",
                "issued_by": "Gov",
                "valid_to": None,
                "review_status": "PENDING",
                "reviewer_comment": None,
                "uploaded_at": now,
            }
        ],
    ]
    out = await organizer_verification.get_my_applications(
        current_user={"id": uid},
        conn=conn,
    )
    assert out[0]["id"] == str(oid)
    assert out[0]["bank_account"]["id"]
    assert out[0]["documents"][0]["case_id"] == str(oid)


@pytest.mark.asyncio
async def test_organizer_verification_save_draft_validation_errors():
    conn = _conn()
    user = {"id": uuid.uuid4()}

    bad_gstin = ApplicationDraftRequest(
        legal_name="Acme",
        business_type=BusinessType.COMPANY,
        state="Gujarat",
        gstin="BAD",
    )
    with patch.object(
        organizer_verification, "validate_gstin", return_value=MagicMock(is_valid=False, error_message="bad GST")
    ):
        with pytest.raises(HTTPException) as exc:
            await organizer_verification.save_application_draft(payload=bad_gstin, current_user=user, conn=conn)
    assert exc.value.status_code == 400

    bad_ifsc = ApplicationDraftRequest(
        legal_name="Acme",
        business_type=BusinessType.COMPANY,
        state="Gujarat",
        ifsc="BADIFSC",
    )
    with patch.object(
        organizer_verification, "validate_ifsc", return_value=MagicMock(is_valid=False, error_message="bad IFSC")
    ):
        with pytest.raises(HTTPException) as exc2:
            await organizer_verification.save_application_draft(payload=bad_ifsc, current_user=user, conn=conn)
    assert exc2.value.status_code == 400


@pytest.mark.asyncio
async def test_organizer_verification_save_existing_status_and_create_paths():
    conn = _conn()
    user = {"id": uuid.uuid4()}
    oid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    payload = ApplicationDraftRequest(
        legal_name="Acme Events",
        business_type=BusinessType.INDIVIDUAL,
        state="Gujarat",
    )

    conn.fetchrow.return_value = {"id": oid, "verification_status": "APPROVED"}
    with pytest.raises(HTTPException) as exc:
        await organizer_verification.save_application_draft(payload=payload, current_user=user, conn=conn)
    assert exc.value.status_code == 400

    profile = {
        "id": oid,
        "user_id": user["id"],
        "legal_name": "Acme Events",
        "business_type": "INDIVIDUAL",
        "state": "Gujarat",
        "pan_masked": None,
        "gstin_masked": None,
        "verification_status": "DRAFT",
        "trust_tier": "TIER_1",
        "created_at": now,
        "updated_at": now,
    }
    conn.fetchrow.side_effect = [
        None,
        profile,
    ]
    out = await organizer_verification.save_application_draft(payload=payload, current_user=user, conn=conn)
    assert out["id"] == str(oid)
    assert out["verification_status"] == "DRAFT"


@pytest.mark.asyncio
async def test_organizer_verification_submit_validation_and_success():
    conn = _conn()
    oid = uuid.uuid4()
    uid = uuid.uuid4()

    incomplete = {
        "id": oid,
        "user_id": uid,
        "legal_name": None,
        "business_type": "COMPANY",
        "state": None,
        "pan_masked": None,
        "gstin_masked": None,
        "verification_status": "DRAFT",
        "trust_tier": "TIER_1",
    }
    conn.fetchrow.side_effect = [incomplete, None]
    conn.fetch.return_value = []
    with pytest.raises(HTTPException) as exc:
        await organizer_verification.submit_application(
            application_id=oid,
            current_user={"id": uid},
            conn=conn,
        )
    assert exc.value.status_code == 400
    assert "Pre-submission validation failed" in str(exc.value.detail)

    now = datetime.now(timezone.utc)
    complete = {
        "id": oid,
        "user_id": uid,
        "legal_name": "Acme Events",
        "business_type": "INDIVIDUAL",
        "state": "Gujarat",
        "pan_masked": "ABCDE1234F",
        "gstin_masked": None,
        "verification_status": "DRAFT",
        "trust_tier": "TIER_1",
    }
    updated = {
        **complete,
        "verification_status": "SUBMITTED",
        "created_at": now,
        "updated_at": now,
    }
    bank = {
        "id": uuid.uuid4(),
        "holder_name": "Acme",
        "ifsc": "HDFC0001234",
        "account_masked": "******9012",
    }
    conn.fetchrow.side_effect = [complete, bank, updated]
    conn.fetch.return_value = [{"doc_type": DocumentType.PAN.value}, {"doc_type": DocumentType.BANK_PROOF.value}]
    with (
        patch.object(organizer_verification, "register_case_fingerprints", new=AsyncMock()),
        patch.object(organizer_verification, "verify_mock_bank_account", return_value={"verified": True}),
    ):
        out = await organizer_verification.submit_application(
            application_id=oid,
            current_user={"id": uid},
            conn=conn,
        )
    assert out["status"] == "success"
    assert out["application"]["id"] == str(oid)


@pytest.mark.asyncio
async def test_organizer_verification_payout_missing_profile_and_success():
    conn = _conn()
    conn.fetchrow.return_value = {"id": uuid.uuid4()}
    with patch.object(
        organizer_verification,
        "evaluate_payout_eligibility",
        new=AsyncMock(return_value={"eligible": False}),
    ) as evaluator:
        out = await organizer_verification.get_my_payout_eligibility(
            current_user={"id": uuid.uuid4()},
            conn=conn,
        )
    assert out == {"eligible": False}
    evaluator.assert_awaited_once()


# ============================================================================
# CANCELLATIONS
# ============================================================================


@pytest.mark.asyncio
async def test_cancellations_fetch_booking_missing_and_auxiliary_data():
    conn = _conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await cancellations._fetch_booking_for_cancellation("b1", "u1", conn)
    assert exc.value.status_code == 404

    booking = {
        "id": "b1",
        "user_id": "u1",
        "status": "confirmed",
        "total_amount": 100.0,
        "start_time": datetime.now(timezone.utc) + timedelta(days=1),
    }
    conn.fetchrow.return_value = booking
    conn.fetch.return_value = [
        {"id": uuid.uuid4(), "row_label": "A", "seat_number": 1, "seat_type": "regular", "price": 50}
    ]
    conn.fetchval.return_value = 2
    out = await cancellations._fetch_booking_for_cancellation("b1", "u1", conn)
    assert len(out["seats_info"]) == 1
    assert out["zone_tickets"] == 2


@pytest.mark.asyncio
async def test_cancellations_refund_status_and_webhook_ignored_branches():
    conn = _conn()
    booking = {
        "id": "b1",
        "user_id": "u1",
        "status": "cancelled",
        "total_amount": 100.0,
        "cancellation_charge": 10.0,
        "refund_amount": 90.0,
        "refund_status": "PENDING",
        "cancelled_at": datetime.now(timezone.utc),
    }
    conn.fetchrow.side_effect = [
        booking,
        {
            "id": uuid.uuid4(),
            "amount": 90,
            "cancellation_charge": 10,
            "status": "PENDING",
            "razorpay_payment_id": "pay1",
            "razorpay_refund_id": None,
            "failure_reason": None,
            "retry_count": 0,
            "last_retried_at": None,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
            "completed_at": None,
        },
    ]
    out = await cancellations.get_booking_refund_status(booking_id="b1", current_user={"id": "u1"}, conn=conn)
    assert out["refund_status"] == "pending"
    assert out["refund"] is not None

    audit = cancellations.AuditEvent("test", source="test", actor_user_id=None)
    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(cancellations, "verify_razorpay_webhook_signature", return_value=True),
    ):
        no_refund = await cancellations._process_refund_webhook(
            b'{"event":"refund.processed","payload":{"refund":{"entity":{}}}}',
            "sig",
            conn,
            audit,
        )
        assert no_refund["status"] == "ignored"

        demo_id = str(uuid.uuid4())
        demo = {
            "event": "refund.processed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rf_demo",
                        "notes": {"ticketflow_demo_transfer_id": demo_id},
                        "receipt": f"tr_{demo_id}",
                    }
                }
            },
        }
        demo_out = await cancellations._process_refund_webhook(json.dumps(demo).encode(), "sig", conn, audit)
        assert demo_out["status"] == "ignored"

        # Reset fetchrow after the earlier side_effect list was consumed.
        conn.fetchrow.side_effect = None
        conn.fetchrow.reset_mock()
        conn.fetchrow.return_value = None
        unmapped = await cancellations._process_refund_webhook(
            b'{"event":"refund.processed","payload":{"refund":{"entity":{"id":"rf1","payment_id":"p1"}}}}',
            "sig",
            conn,
            audit,
        )
        assert unmapped["status"] == "ignored"


@pytest.mark.asyncio
async def test_cancellations_webhook_processed_failed_and_duplicate():
    conn = _conn()
    rid = uuid.uuid4()
    bid = uuid.uuid4()
    uid = uuid.uuid4()
    base = {
        "id": rid,
        "booking_id": bid,
        "user_id": uid,
        "payment_id": uuid.uuid4(),
        "amount": 100.0,
        "status": "PENDING",
        "event_title": "Movie",
        "user_email": "u@example.com",
        "user_name": "User",
    }
    audit = cancellations.AuditEvent("test", source="test", actor_user_id=None)

    with (
        patch.object(cancellations, "RAZORPAY_WEBHOOK_SECRET", "secret"),
        patch.object(cancellations, "verify_razorpay_webhook_signature", return_value=True),
        patch.object(cancellations, "create_notification", new=AsyncMock()),
        patch.object(cancellations, "send_refund_status_email", new=AsyncMock()),
        patch.object(cancellations, "notify_admins", new=AsyncMock()),
    ):
        conn.fetchrow.return_value = base
        processed = {
            "event": "refund.processed",
            "payload": {"refund": {"entity": {"id": "rf1", "payment_id": "pay1", "amount": 10000, "currency": "INR"}}},
        }
        out = await cancellations._process_refund_webhook(json.dumps(processed).encode(), "sig", conn, audit)
        assert out == {"status": "success", "event": "refund.processed"}

        conn.fetchrow.return_value = {**base, "status": "REFUNDED"}
        dup = await cancellations._process_refund_webhook(json.dumps(processed).encode(), "sig", conn, audit)
        assert dup["status"] == "duplicate"

        conn.fetchrow.return_value = {**base, "status": "PENDING"}
        failed = {
            "event": "refund.failed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rf2",
                        "payment_id": "pay2",
                        "error_description": "Gateway rejected",
                    }
                }
            },
        }
        out2 = await cancellations._process_refund_webhook(json.dumps(failed).encode(), "sig", conn, audit)
        assert out2 == {"status": "success", "event": "refund.failed"}


@pytest.mark.asyncio
async def test_cancellations_admin_listing_and_retry():
    conn = _conn()
    admin = {"id": uuid.uuid4(), "roles": ["admin"]}
    now = datetime.now(timezone.utc)
    conn.fetch.return_value = [
        {
            "booking_id": uuid.uuid4(),
            "total_amount": 100.0,
            "cancellation_charge": 10.0,
            "refund_amount": 90.0,
            "refund_status": "REFUNDED",
            "cancellation_reason": "Changed plans",
            "cancellation_notes": None,
            "cancelled_at": now,
            "user_id": uuid.uuid4(),
            "customer_name": "User",
            "customer_email": "u@example.com",
            "event_title": "Movie",
            "start_time": now,
            "refund_id": uuid.uuid4(),
            "detailed_refund_status": "PROCESSED",
            "razorpay_refund_id": "rf1",
            "failure_reason": None,
            "retry_count": 1,
        }
    ]
    out = await cancellations.list_admin_cancellations(
        search="User",
        refund_status="refunded",
        current_admin=admin,
        conn=conn,
    )
    assert len(out) == 1

    refund_id = str(uuid.uuid4())
    conn.fetchrow.return_value = {
        "id": refund_id,
        "booking_id": uuid.uuid4(),
        "amount": 90.0,
        "razorpay_payment_id": "pay1",
        "status": "FAILED",
    }
    with patch.object(
        cancellations,
        "initiate_razorpay_refund",
        new=AsyncMock(return_value={"id": "rf-new", "status": "processed"}),
    ):
        retry = await cancellations.retry_failed_refund(
            refund_id=refund_id,
            req=RetryRefundRequest(reason="Customer retry"),
            current_admin=admin,
            conn=conn,
        )
    assert retry["status"] == "success"
    assert retry["razorpay_refund_id"] == "rf-new"


@pytest.mark.asyncio
async def test_cancellations_retry_failure_and_missing():
    conn = _conn()
    admin = {"id": uuid.uuid4(), "roles": ["admin"]}
    refund_id = str(uuid.uuid4())

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await cancellations.retry_failed_refund(
            refund_id=refund_id,
            req=RetryRefundRequest(reason="Retry now"),
            current_admin=admin,
            conn=conn,
        )
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {
        "id": refund_id,
        "booking_id": uuid.uuid4(),
        "amount": 90.0,
        "razorpay_payment_id": "pay1",
        "status": "PROCESSED",
    }
    with pytest.raises(HTTPException) as exc2:
        await cancellations.retry_failed_refund(
            refund_id=refund_id,
            req=RetryRefundRequest(reason="Retry now"),
            current_admin=admin,
            conn=conn,
        )
    assert exc2.value.status_code == 400

    conn.fetchrow.return_value = {
        "id": refund_id,
        "booking_id": uuid.uuid4(),
        "amount": 90.0,
        "razorpay_payment_id": "pay1",
        "status": "FAILED",
    }
    with patch.object(
        cancellations,
        "initiate_razorpay_refund",
        new=AsyncMock(side_effect=RuntimeError("gateway down")),
    ):
        with pytest.raises(HTTPException) as exc3:
            await cancellations.retry_failed_refund(
                refund_id=refund_id,
                req=RetryRefundRequest(reason="Retry now"),
                current_admin=admin,
                conn=conn,
            )
    assert exc3.value.status_code == 500


# ============================================================================
# MAIN
# ============================================================================


def test_main_root_and_health():
    import main

    assert main.root() == {"status": "ok", "service": "TicketFlow API"}
    assert main.health() == {"status": "healthy"}


@pytest.mark.asyncio
async def test_main_cleanup_expired_locks_one_iteration_then_cancel(monkeypatch):
    import main

    class FakeManager:
        async def broadcast(self, *args, **kwargs):
            self.called = True

    rows = [
        {"show_id": uuid.uuid4(), "id": uuid.uuid4()},
        {"show_id": uuid.uuid4(), "id": uuid.uuid4()},
        {"show_id": uuid.uuid4(), "id": uuid.uuid4()},
    ]
    conn = AsyncMock()
    conn.fetch.return_value = rows
    pool = MagicMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool.acquire.return_value = acquire

    async def stop_sleep(_):
        raise asyncio.CancelledError

    monkeypatch.setattr(main, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(main, "expire_pending_transfers", AsyncMock())
    monkeypatch.setattr(main, "reconcile_pending", AsyncMock())
    monkeypatch.setattr(main, "deliver_pending", AsyncMock())
    monkeypatch.setattr(main.asyncio, "sleep", stop_sleep)
    monkeypatch.setattr(main, "manager", FakeManager(), raising=False)

    with patch("routers.seats.manager", FakeManager()):
        with pytest.raises(asyncio.CancelledError):
            await main._cleanup_expired_locks()


@pytest.mark.asyncio
async def test_main_listen_seat_events_cancelled(monkeypatch):
    import main

    async def stop_sleep(_):
        raise asyncio.CancelledError

    monkeypatch.setattr(main, "get_pool", AsyncMock(side_effect=RuntimeError("db unavailable")))
    monkeypatch.setattr(main.asyncio, "sleep", stop_sleep)

    # The listener catches ordinary exceptions and then sleeps; the patched
    # sleep cancels the task on the first retry.
    with pytest.raises(asyncio.CancelledError):
        await main._listen_seat_events()
