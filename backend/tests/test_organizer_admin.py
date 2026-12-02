import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

import routers.organizer_admin as oa


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def make_conn():
    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=FakeTransaction())
    return conn


def admin():
    return {
        "id": uuid.uuid4(),
        "roles": ["admin"],
    }


# ---------------------------------------------------------------------------
# get_review_queue
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_review_queue_returns_serialized_rows():
    conn = make_conn()

    case_id = uuid.uuid4()
    user_id = uuid.uuid4()
    reviewer_id = uuid.uuid4()

    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    updated_at = datetime(2026, 1, 2, 10, 0, tzinfo=timezone.utc)
    claimed_at = datetime(2026, 1, 2, 11, 0, tzinfo=timezone.utc)
    claim_expires_at = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)

    conn.fetch.return_value = [
        {
            "id": case_id,
            "user_id": user_id,
            "reviewer_id": reviewer_id,
            "created_at": created_at,
            "updated_at": updated_at,
            "claimed_at": claimed_at,
            "claim_expires_at": claim_expires_at,
            "verification_status": "SUBMITTED",
        }
    ]

    result = await oa.get_review_queue(
        status_filter=None,
        current_admin=admin(),
        conn=conn,
    )

    assert result["count"] == 1
    assert len(result["cases"]) == 1

    case = result["cases"][0]

    assert case["id"] == str(case_id)
    assert case["user_id"] == str(user_id)
    assert case["reviewer_id"] == str(reviewer_id)

    assert case["created_at"] == created_at.isoformat()
    assert case["updated_at"] == updated_at.isoformat()
    assert case["claimed_at"] == claimed_at.isoformat()
    assert case["claim_expires_at"] == claim_expires_at.isoformat()

    conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_review_queue_with_status_filter():
    conn = make_conn()

    conn.fetch.return_value = [
        {
            "id": uuid.uuid4(),
            "user_id": uuid.uuid4(),
            "reviewer_id": None,
            "created_at": None,
            "updated_at": None,
            "claimed_at": None,
            "claim_expires_at": None,
            "verification_status": "IN_REVIEW",
        }
    ]

    result = await oa.get_review_queue(
        status_filter="in_review",
        current_admin=admin(),
        conn=conn,
    )

    assert result["count"] == 1
    assert result["cases"][0]["verification_status"] == "IN_REVIEW"

    conn.fetch.assert_awaited_once()

    args = conn.fetch.await_args.args
    assert args[1] == "IN_REVIEW"


@pytest.mark.asyncio
async def test_get_review_queue_handles_nullable_fields():
    conn = make_conn()

    case_id = uuid.uuid4()
    user_id = uuid.uuid4()

    conn.fetch.return_value = [
        {
            "id": case_id,
            "user_id": user_id,
            "reviewer_id": None,
            "created_at": None,
            "updated_at": None,
            "claimed_at": None,
            "claim_expires_at": None,
            "verification_status": "CHANGES_REQUESTED",
        }
    ]

    result = await oa.get_review_queue(
        status_filter=None,
        current_admin=admin(),
        conn=conn,
    )

    case = result["cases"][0]

    assert case["id"] == str(case_id)
    assert case["user_id"] == str(user_id)

    assert case["reviewer_id"] is None
    assert case["created_at"] is None
    assert case["updated_at"] is None
    assert case["claimed_at"] is None
    assert case["claim_expires_at"] is None


# ---------------------------------------------------------------------------
# get_organizer_review_workspace
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_organizer_review_workspace_not_found():
    conn = make_conn()

    conn.fetchrow.return_value = None

    organizer_id = uuid.uuid4()

    with pytest.raises(HTTPException) as exc:
        await oa.get_organizer_review_workspace(
            organizer_id=organizer_id,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Organizer application not found"


@pytest.mark.asyncio
async def test_get_organizer_review_workspace_success(monkeypatch):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()
    bank_id = uuid.uuid4()
    document_id = uuid.uuid4()

    profile_row = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "pan_masked": "ABCDE1234F",
        "gstin_masked": "22ABCDE1234F1Z5",
        "trust_tier": "TIER_1",
        "verification_status": "IN_REVIEW",
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
        "reviewer_id": None,
    }

    bank_row = {
        "id": bank_id,
        "organizer_id": organizer_id,
        "holder_name": "Test Organizer",
        "ifsc": "TEST0001234",
        "account_hash": "hash123",
        "account_masked": "XXXX1234",
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }

    document_row = {
        "id": document_id,
        "case_id": organizer_id,
        "uploaded_by": user_id,
        "reviewed_by": None,
        "valid_to": None,
        "uploaded_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "reviewed_at": None,
        "document_type": "PAN",
        "review_status": "PENDING",
    }

    # First fetchrow = profile, second fetchrow = bank account.
    conn.fetchrow.side_effect = [profile_row, bank_row]

    conn.fetch.return_value = [document_row]

    conn.fetchval.return_value = False

    monkeypatch.setattr(
        oa,
        "verify_mock_bank_account",
        MagicMock(return_value={"verified": True}),
    )

    # get_view_url() returns signed_url and expires_at.
    # The router converts these into view_url and url_expires_at.
    monkeypatch.setattr(
        oa,
        "get_view_url",
        AsyncMock(
            return_value={
                "signed_url": "https://example.com/document",
                "expires_at": "2026-01-03T00:00:00+00:00",
            }
        ),
    )

    monkeypatch.setattr(
        oa,
        "check_duplicate_collisions",
        AsyncMock(return_value=[]),
    )

    monkeypatch.setattr(
        oa,
        "assess_organizer_risk",
        MagicMock(return_value={"risk_level": "LOW"}),
    )

    result = await oa.get_organizer_review_workspace(
        organizer_id=organizer_id,
        current_admin=admin(),
        conn=conn,
    )

    assert result["organizer"]["id"] == str(organizer_id)
    assert result["organizer"]["user_id"] == str(user_id)

    assert result["bank_account"]["id"] == str(bank_id)
    assert result["bank_verification"] == {"verified": True}

    assert len(result["documents"]) == 1

    document = result["documents"][0]

    assert document["id"] == str(document_id)
    assert document["case_id"] == str(organizer_id)
    assert document["uploaded_by"] == str(user_id)
    assert document["reviewed_by"] is None

    assert document["view_url"] == "https://example.com/document"

    assert result["duplicate_collisions"] == []
    assert result["risk_assessment"] == {"risk_level": "LOW"}
# ---------------------------------------------------------------------------
# claim_organizer_case
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_claim_organizer_case_not_found():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await oa.claim_organizer_case(
            organizer_id=organizer_id,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Organizer application not found"


@pytest.mark.asyncio
async def test_claim_organizer_case_invalid_status():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "verification_status": "APPROVED",
        "reviewer_id": None,
        "claim_expires_at": None,
    }

    with pytest.raises(HTTPException) as exc:
        await oa.claim_organizer_case(
            organizer_id=organizer_id,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == "Cannot claim application in 'APPROVED' state."


@pytest.mark.asyncio
async def test_claim_organizer_case_already_claimed_by_other_admin():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    other_admin_id = uuid.uuid4()

    current_admin = admin()

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "verification_status": "IN_REVIEW",
        "reviewer_id": other_admin_id,
        "claim_expires_at": datetime.now(timezone.utc),
    }

    # Make the expiry definitely in the future.
    conn.fetchrow.return_value["claim_expires_at"] = (
        datetime.now(timezone.utc).replace(microsecond=0)
        + __import__("datetime").timedelta(minutes=30)
    )

    with pytest.raises(HTTPException) as exc:
        await oa.claim_organizer_case(
            organizer_id=organizer_id,
            current_admin=current_admin,
            conn=conn,
        )

    assert exc.value.status_code == 409
    assert exc.value.detail == (
        "Case is already claimed by another reviewer. "
        "Please choose another case."
    )


@pytest.mark.asyncio
async def test_claim_organizer_case_success():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    current_admin = {
        "id": admin_id,
        "roles": ["admin"],
    }

    claimed_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    claim_expires_at = datetime(
        2026, 1, 1, 10, 30, tzinfo=timezone.utc
    )

    conn.fetchrow.side_effect = [
        {
            "id": organizer_id,
            "verification_status": "SUBMITTED",
            "reviewer_id": None,
            "claim_expires_at": None,
        },
        {
            "id": organizer_id,
            "reviewer_id": admin_id,
            "claimed_at": claimed_at,
            "claim_expires_at": claim_expires_at,
            "verification_status": "IN_REVIEW",
        },
    ]

    result = await oa.claim_organizer_case(
        organizer_id=organizer_id,
        current_admin=current_admin,
        conn=conn,
    )

    assert result["message"] == "Case claimed successfully"
    assert result["case_id"] == str(organizer_id)
    assert result["reviewer_id"] == str(admin_id)
    assert result["status"] == "IN_REVIEW"
    assert result["claimed_at"] == claimed_at.isoformat()
    assert result["claim_expires_at"] == claim_expires_at.isoformat()

    assert conn.fetchrow.await_count == 2


@pytest.mark.asyncio
async def test_claim_organizer_case_allows_expired_claim():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    other_admin_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    current_admin = {
        "id": admin_id,
        "roles": ["admin"],
    }

    expired_at = (
        datetime.now(timezone.utc)
        - __import__("datetime").timedelta(minutes=30)
    )

    claimed_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    new_expiry = datetime(
        2026, 1, 1, 10, 30, tzinfo=timezone.utc
    )

    conn.fetchrow.side_effect = [
        {
            "id": organizer_id,
            "verification_status": "IN_REVIEW",
            "reviewer_id": other_admin_id,
            "claim_expires_at": expired_at,
        },
        {
            "id": organizer_id,
            "reviewer_id": admin_id,
            "claimed_at": claimed_at,
            "claim_expires_at": new_expiry,
            "verification_status": "IN_REVIEW",
        },
    ]

    result = await oa.claim_organizer_case(
        organizer_id=organizer_id,
        current_admin=current_admin,
        conn=conn,
    )

    assert result["message"] == "Case claimed successfully"
    assert result["case_id"] == str(organizer_id)
    assert result["reviewer_id"] == str(admin_id)
    assert result["status"] == "IN_REVIEW"

    assert conn.fetchrow.await_count == 2

# ---------------------------------------------------------------------------
# release_organizer_case
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_release_organizer_case_not_found():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await oa.release_organizer_case(
            organizer_id=organizer_id,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Organizer application not found"


@pytest.mark.asyncio
async def test_release_organizer_case_forbidden_for_other_reviewer():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    other_admin_id = uuid.uuid4()

    current_admin = {
        "id": uuid.uuid4(),
        "roles": ["reviewer"],
    }

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "verification_status": "IN_REVIEW",
        "reviewer_id": other_admin_id,
    }

    with pytest.raises(HTTPException) as exc:
        await oa.release_organizer_case(
            organizer_id=organizer_id,
            current_admin=current_admin,
            conn=conn,
        )

    assert exc.value.status_code == 403
    assert exc.value.detail == (
        "You can only release cases claimed by yourself"
    )


@pytest.mark.asyncio
async def test_release_organizer_case_success_for_current_reviewer():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    current_admin = {
        "id": admin_id,
        "roles": ["reviewer"],
    }

    conn.fetchrow.side_effect = [
        {
            "id": organizer_id,
            "verification_status": "IN_REVIEW",
            "reviewer_id": admin_id,
        },
        {
            "id": organizer_id,
            "verification_status": "SUBMITTED",
        },
    ]

    result = await oa.release_organizer_case(
        organizer_id=organizer_id,
        current_admin=current_admin,
        conn=conn,
    )

    assert result == {
        "message": "Case released back to review queue",
        "case_id": str(organizer_id),
        "status": "SUBMITTED",
    }

    assert conn.fetchrow.await_count == 2


@pytest.mark.asyncio
async def test_release_organizer_case_admin_can_release_other_reviewer():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    other_admin_id = uuid.uuid4()

    current_admin = {
        "id": uuid.uuid4(),
        "roles": ["admin"],
    }

    conn.fetchrow.side_effect = [
        {
            "id": organizer_id,
            "verification_status": "IN_REVIEW",
            "reviewer_id": other_admin_id,
        },
        {
            "id": organizer_id,
            "verification_status": "SUBMITTED",
        },
    ]

    result = await oa.release_organizer_case(
        organizer_id=organizer_id,
        current_admin=current_admin,
        conn=conn,
    )

    assert result["message"] == "Case released back to review queue"
    assert result["case_id"] == str(organizer_id)
    assert result["status"] == "SUBMITTED"


# ---------------------------------------------------------------------------
# review_document
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_review_document_rejected_without_comment():
    conn = make_conn()

    document_id = uuid.uuid4()

    payload = oa.DocumentReviewRequest(
        review_status=oa.ReviewStatus.REJECTED,
        reviewer_comment="",
    )

    with pytest.raises(HTTPException) as exc:
        await oa.review_document(
            document_id=document_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == (
        "A reviewer comment is mandatory when rejecting or "
        "requesting changes on a document."
    )

    conn.fetchrow.assert_not_awaited()


@pytest.mark.asyncio
async def test_review_document_changes_requested_without_comment():
    conn = make_conn()

    document_id = uuid.uuid4()

    payload = oa.DocumentReviewRequest(
        review_status=oa.ReviewStatus.CHANGES_REQUESTED,
        reviewer_comment="   ",
    )

    with pytest.raises(HTTPException) as exc:
        await oa.review_document(
            document_id=document_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == (
        "A reviewer comment is mandatory when rejecting or "
        "requesting changes on a document."
    )

    conn.fetchrow.assert_not_awaited()


@pytest.mark.asyncio
async def test_review_document_not_found():
    conn = make_conn()

    document_id = uuid.uuid4()

    payload = oa.DocumentReviewRequest(
        review_status=oa.ReviewStatus.APPROVED,
    )

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await oa.review_document(
            document_id=document_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Verification document not found"


@pytest.mark.asyncio
async def test_review_document_approved_success():
    conn = make_conn()

    document_id = uuid.uuid4()
    case_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    reviewed_at = datetime(
        2026, 1, 3, 12, 0, tzinfo=timezone.utc
    )

    payload = oa.DocumentReviewRequest(
        review_status=oa.ReviewStatus.APPROVED,
    )

    conn.fetchrow.side_effect = [
        {
            "id": document_id,
            "case_id": case_id,
            "doc_type": "PAN",
            "version": 1,
            "review_status": "PENDING",
        },
        {
            "id": document_id,
            "case_id": case_id,
            "doc_type": "PAN",
            "version": 1,
            "review_status": "APPROVED",
            "reviewer_comment": None,
            "reviewed_at": reviewed_at,
        },
    ]

    result = await oa.review_document(
        document_id=document_id,
        payload=payload,
        current_admin={
            "id": admin_id,
            "roles": ["admin"],
        },
        conn=conn,
    )

    assert result["message"] == "Document PAN status updated to APPROVED"

    document = result["document"]

    assert document["id"] == str(document_id)
    assert document["case_id"] == str(case_id)
    assert document["doc_type"] == "PAN"
    assert document["version"] == 1
    assert document["review_status"] == "APPROVED"
    assert document["reviewer_comment"] is None
    assert document["reviewed_at"] == reviewed_at.isoformat()

    assert conn.fetchrow.await_count == 2


@pytest.mark.asyncio
async def test_review_document_rejected_with_comment():
    conn = make_conn()

    document_id = uuid.uuid4()
    case_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    reviewed_at = datetime(
        2026, 1, 3, 12, 0, tzinfo=timezone.utc
    )

    payload = oa.DocumentReviewRequest(
        review_status=oa.ReviewStatus.REJECTED,
        reviewer_comment="  Invalid PAN document  ",
    )

    conn.fetchrow.side_effect = [
        {
            "id": document_id,
            "case_id": case_id,
            "doc_type": "PAN",
            "version": 1,
            "review_status": "PENDING",
        },
        {
            "id": document_id,
            "case_id": case_id,
            "doc_type": "PAN",
            "version": 1,
            "review_status": "REJECTED",
            "reviewer_comment": "Invalid PAN document",
            "reviewed_at": reviewed_at,
        },
    ]

    result = await oa.review_document(
        document_id=document_id,
        payload=payload,
        current_admin={
            "id": admin_id,
            "roles": ["admin"],
        },
        conn=conn,
    )

    assert result["message"] == "Document PAN status updated to REJECTED"

    document = result["document"]

    assert document["review_status"] == "REJECTED"
    assert document["reviewer_comment"] == "Invalid PAN document"
    assert document["reviewed_at"] == reviewed_at.isoformat()

# ---------------------------------------------------------------------------
# make_verification_decision
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_make_verification_decision_invalid_decision():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    # Bypass Pydantic validation so we can exercise the router's
    # defensive invalid-decision branch.
    payload = oa.VerificationDecisionRequest.model_construct(
        decision="INVALID",
        comments=None,
        rejection_reason=None,
    )

    with pytest.raises(HTTPException) as exc:
        await oa.make_verification_decision(
            organizer_id=organizer_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == (
        "Decision must be APPROVED, REJECTED, or CHANGES_REQUESTED"
    )


@pytest.mark.asyncio
async def test_make_verification_decision_rejected_without_reason():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.REJECTED,
        rejection_reason="   ",
    )

    with pytest.raises(HTTPException) as exc:
        await oa.make_verification_decision(
            organizer_id=organizer_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == (
        "Rejection reason is mandatory when rejecting an application"
    )


@pytest.mark.asyncio
async def test_make_verification_decision_changes_requested_without_comments():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.CHANGES_REQUESTED,
        comments="   ",
    )

    with pytest.raises(HTTPException) as exc:
        await oa.make_verification_decision(
            organizer_id=organizer_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == (
        "Instructions/comments are mandatory when requesting changes"
    )


@pytest.mark.asyncio
async def test_make_verification_decision_organizer_not_found():
    conn = make_conn()

    organizer_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.APPROVED,
    )

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await oa.make_verification_decision(
            organizer_id=organizer_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Organizer application not found"


@pytest.mark.asyncio
async def test_make_verification_decision_invalid_current_status():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.APPROVED,
    )

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "verification_status": "REJECTED",
        "trust_tier": "TIER_2",
    }

    with pytest.raises(HTTPException) as exc:
        await oa.make_verification_decision(
            organizer_id=organizer_id,
            payload=payload,
            current_admin=admin(),
            conn=conn,
        )

    assert exc.value.status_code == 400
    assert exc.value.detail == (
        "Cannot make decision on application currently in 'REJECTED' state."
    )


@pytest.mark.asyncio
async def test_make_verification_decision_approved_success(monkeypatch):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()
    admin_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.APPROVED,
        comments="  Application approved after review  ",
    )

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "verification_status": "IN_REVIEW",
        "trust_tier": "TIER_2",
    }

    # APPROVED path fetches PAN, GSTIN and bank account
    # for duplicate fingerprints.
    conn.fetchval.side_effect = [
        "ABCDE1234F",
        "22ABCDE1234F1Z5",
        "XXXX1234",
    ]

    monkeypatch.setattr(
        oa,
        "register_case_fingerprints",
        AsyncMock(return_value=None),
    )

    result = await oa.make_verification_decision(
        organizer_id=organizer_id,
        payload=payload,
        current_admin={
            "id": admin_id,
            "roles": ["admin"],
        },
        conn=conn,
    )

    assert result["case_id"] == str(organizer_id)
    assert result["status"] == "success"

    # Profile update + bank verification + notification.
    assert conn.execute.await_count == 3

    oa.register_case_fingerprints.assert_awaited_once()

    fingerprint_kwargs = (
        oa.register_case_fingerprints.await_args.kwargs
    )

    assert fingerprint_kwargs["conn"] is conn
    assert fingerprint_kwargs["case_id"] == organizer_id
    assert fingerprint_kwargs["pan"] == "ABCDE1234F"
    assert fingerprint_kwargs["gstin"] == "22ABCDE1234F1Z5"
    assert fingerprint_kwargs["bank_account"] == "XXXX1234"

    assert conn.fetchval.await_count == 3

@pytest.mark.asyncio
async def test_make_verification_decision_approved_uses_default_tier(
    monkeypatch,
):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.APPROVED,
    )

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "verification_status": "SUBMITTED",
        "trust_tier": None,
    }

    conn.fetchval.side_effect = [
        "ABCDE1234F",
        "22ABCDE1234F1Z5",
        "XXXX1234",
    ]

    monkeypatch.setattr(
        oa,
        "register_case_fingerprints",
        AsyncMock(return_value=None),
    )

    await oa.make_verification_decision(
        organizer_id=organizer_id,
        payload=payload,
        current_admin=admin(),
        conn=conn,
    )

    # First execute is the organizer profile update.
    first_execute_args = conn.execute.await_args_list[0].args

    assert first_execute_args[1] == "TIER_1"
    assert first_execute_args[2] == "Application approved"


@pytest.mark.asyncio
async def test_make_verification_decision_rejected_success():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.REJECTED,
        rejection_reason="  PAN verification failed  ",
        comments="  Please correct the submitted details  ",
    )

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "verification_status": "IN_REVIEW",
        "trust_tier": "TIER_1",
    }

    result = await oa.make_verification_decision(
        organizer_id=organizer_id,
        payload=payload,
        current_admin=admin(),
        conn=conn,
    )

    assert result["case_id"] == str(organizer_id)
    assert result["status"] == "success"

    # Profile update + notification.
    assert conn.execute.await_count == 2


@pytest.mark.asyncio
async def test_make_verification_decision_changes_requested_success():
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()

    payload = oa.VerificationDecisionRequest(
        decision=oa.VerificationStatus.CHANGES_REQUESTED,
        comments="  Please upload a clearer PAN document  ",
    )

    conn.fetchrow.return_value = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "verification_status": "SUBMITTED",
        "trust_tier": "TIER_1",
    }

    result = await oa.make_verification_decision(
        organizer_id=organizer_id,
        payload=payload,
        current_admin=admin(),
        conn=conn,
    )

    assert result["case_id"] == str(organizer_id)
    assert result["status"] == "success"

    # Profile update + notification.
    assert conn.execute.await_count == 2
# ---------------------------------------------------------------------------
# get_organizer_review_workspace - edge cases
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_organizer_review_workspace_without_bank_account(monkeypatch):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()
    document_id = uuid.uuid4()

    profile_row = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "pan_masked": "ABCDE1234F",
        "gstin_masked": "22ABCDE1234F1Z5",
        "trust_tier": "TIER_1",
        "verification_status": "IN_REVIEW",
        "created_at": None,
        "updated_at": None,
        "reviewer_id": None,
        "claimed_at": None,
        "claim_expires_at": None,
    }

    document_row = {
        "id": document_id,
        "case_id": organizer_id,
        "uploaded_by": None,
        "reviewed_by": None,
        "valid_to": None,
        "uploaded_at": None,
        "reviewed_at": None,
        "document_type": "PAN",
        "review_status": "PENDING",
    }

    # First fetchrow = profile, second fetchrow = no bank account.
    conn.fetchrow.side_effect = [profile_row, None]
    conn.fetch.return_value = [document_row]
    conn.fetchval.return_value = False

    monkeypatch.setattr(
        oa,
        "get_view_url",
        AsyncMock(
            return_value={
                "signed_url": "https://example.com/document",
                "expires_at": "2026-01-03T00:00:00+00:00",
            }
        ),
    )

    monkeypatch.setattr(
        oa,
        "check_duplicate_collisions",
        AsyncMock(return_value=[]),
    )

    monkeypatch.setattr(
        oa,
        "assess_organizer_risk",
        MagicMock(return_value={"risk_level": "LOW"}),
    )

    result = await oa.get_organizer_review_workspace(
        organizer_id=organizer_id,
        current_admin=admin(),
        conn=conn,
    )

    assert result["bank_account"] is None
    assert result["bank_verification"] is None
    assert result["duplicate_collisions"] == []
    assert result["risk_assessment"] == {"risk_level": "LOW"}

    document = result["documents"][0]
    assert document["uploaded_by"] is None
    assert document["reviewed_by"] is None
    assert document["valid_to"] is None
    assert document["uploaded_at"] is None
    assert document["reviewed_at"] is None


@pytest.mark.asyncio
async def test_get_organizer_review_workspace_document_view_url_failure(
    monkeypatch,
):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()
    document_id = uuid.uuid4()

    profile_row = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "pan_masked": "ABCDE1234F",
        "gstin_masked": "22ABCDE1234F1Z5",
        "trust_tier": "TIER_1",
        "verification_status": "IN_REVIEW",
        "created_at": None,
        "updated_at": None,
        "reviewer_id": None,
    }

    document_row = {
        "id": document_id,
        "case_id": organizer_id,
        "uploaded_by": user_id,
        "reviewed_by": None,
        "valid_to": None,
        "uploaded_at": None,
        "reviewed_at": None,
        "document_type": "PAN",
        "review_status": "PENDING",
    }

    conn.fetchrow.side_effect = [profile_row, None]
    conn.fetch.return_value = [document_row]

    monkeypatch.setattr(
        oa,
        "get_view_url",
        AsyncMock(side_effect=Exception("document vault unavailable")),
    )

    monkeypatch.setattr(
        oa,
        "check_duplicate_collisions",
        AsyncMock(return_value=[]),
    )

    monkeypatch.setattr(
        oa,
        "assess_organizer_risk",
        MagicMock(return_value={"risk_level": "LOW"}),
    )

    result = await oa.get_organizer_review_workspace(
        organizer_id=organizer_id,
        current_admin=admin(),
        conn=conn,
    )

    document = result["documents"][0]

    assert document["view_url"] is None
    assert result["bank_account"] is None
    assert result["bank_verification"] is None


@pytest.mark.asyncio
async def test_get_organizer_review_workspace_bank_nullable_timestamps(
    monkeypatch,
):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()
    bank_id = uuid.uuid4()

    profile_row = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "pan_masked": "ABCDE1234F",
        "gstin_masked": "22ABCDE1234F1Z5",
        "trust_tier": "TIER_1",
        "verification_status": "IN_REVIEW",
        "created_at": None,
        "updated_at": None,
        "reviewer_id": None,
    }

    bank_row = {
        "id": bank_id,
        "holder_name": "Test Organizer",
        "ifsc": "TEST0001234",
        "account_hash": "hash123",
        "account_masked": "XXXX1234",
        "verified": False,
        "created_at": None,
        "updated_at": None,
    }

    conn.fetchrow.side_effect = [profile_row, bank_row]
    conn.fetch.return_value = []
    
    monkeypatch.setattr(
        oa,
        "verify_mock_bank_account",
        MagicMock(return_value={"verified": False}),
    )

    monkeypatch.setattr(
        oa,
        "check_duplicate_collisions",
        AsyncMock(return_value=[]),
    )

    monkeypatch.setattr(
        oa,
        "assess_organizer_risk",
        MagicMock(return_value={"risk_level": "LOW"}),
    )

    result = await oa.get_organizer_review_workspace(
        organizer_id=organizer_id,
        current_admin=admin(),
        conn=conn,
    )

    assert result["bank_account"]["id"] == str(bank_id)
    assert result["bank_account"]["created_at"] is None
    assert result["bank_account"]["updated_at"] is None
    assert result["bank_verification"] == {"verified": False}


@pytest.mark.asyncio
async def test_get_organizer_review_workspace_profile_nullable_dates(
    monkeypatch,
):
    conn = make_conn()

    organizer_id = uuid.uuid4()
    user_id = uuid.uuid4()

    profile_row = {
        "id": organizer_id,
        "user_id": user_id,
        "legal_name": "Test Organizer",
        "pan_masked": None,
        "gstin_masked": None,
        "trust_tier": None,
        "verification_status": "SUBMITTED",
        "created_at": None,
        "updated_at": None,
        "reviewer_id": None,
        "claimed_at": None,
        "claim_expires_at": None,
    }

    conn.fetchrow.side_effect = [profile_row, None]
    conn.fetch.return_value = []

    monkeypatch.setattr(
        oa,
        "check_duplicate_collisions",
        AsyncMock(return_value=[]),
    )

    monkeypatch.setattr(
        oa,
        "assess_organizer_risk",
        MagicMock(return_value={"risk_level": "LOW"}),
    )

    result = await oa.get_organizer_review_workspace(
        organizer_id=organizer_id,
        current_admin=admin(),
        conn=conn,
    )

    organizer = result["organizer"]

    assert organizer["id"] == str(organizer_id)
    assert organizer["user_id"] == str(user_id)
    assert organizer["reviewer_id"] is None
    assert organizer["created_at"] is None
    assert organizer["updated_at"] is None
    assert organizer["claimed_at"] is None
    assert organizer["claim_expires_at"] is None

    assert result["bank_account"] is None
    assert result["bank_verification"] is None