import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from services import verification as v


from unittest.mock import AsyncMock, MagicMock


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def make_conn():
    conn = AsyncMock()

    # asyncpg uses transaction() as a synchronous factory
    # returning an async context manager.
    conn.transaction = MagicMock(return_value=FakeTransaction())

    return conn


# ============================================================
# log_action
# ============================================================

@pytest.mark.asyncio
async def test_log_action_inserts_audit_event():
    conn = make_conn()

    actor_id = uuid.uuid4()
    entity_id = uuid.uuid4()

    await v.log_action(
        conn,
        actor_id=actor_id,
        actor_role="admin",
        action="approve",
        entity_type="verification_case",
        entity_id=entity_id,
        before={"status": "IN_REVIEW"},
        after={"status": "APPROVED"},
        reason="Documents verified",
    )

    conn.execute.assert_awaited_once()

    args = conn.execute.await_args.args

    assert actor_id in args
    assert entity_id in args
    assert "approve" in args
    assert "Documents verified" in args


# ============================================================
# transition_case — validation
# ============================================================

@pytest.mark.asyncio
async def test_transition_case_rejects_unsupported_action():
    conn = make_conn()

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="invalid_action",
            actor_id=uuid.uuid4(),
            actor_role="admin",
        )

    assert exc.value.status_code == 400
    assert "Unsupported case action" in exc.value.detail


@pytest.mark.asyncio
async def test_transition_case_requires_reason():
    conn = make_conn()

    for action in ("request_changes", "reject", "suspend"):
        with pytest.raises(HTTPException) as exc:
            await v.transition_case(
                conn,
                case_id=uuid.uuid4(),
                action=action,
                actor_id=uuid.uuid4(),
                actor_role="admin",
                reason="   ",
            )

        assert exc.value.status_code == 422
        assert "reason is required" in exc.value.detail


# ============================================================
# transition_case — database/state failures
# ============================================================

@pytest.mark.asyncio
async def test_transition_case_not_found():
    conn = make_conn()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="approve",
            actor_id=uuid.uuid4(),
            actor_role="admin",
        )

    assert exc.value.status_code == 404
    assert "not found" in exc.value.detail


@pytest.mark.asyncio
async def test_transition_case_rejects_stale_version():
    conn = make_conn()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": uuid.uuid4(),
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 5,
    }

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="approve",
            actor_id=uuid.uuid4(),
            actor_role="admin",
            expected_version=4,
        )

    assert exc.value.status_code == 409
    assert "changed since it was loaded" in exc.value.detail


@pytest.mark.asyncio
async def test_transition_case_requires_in_review_status():
    conn = make_conn()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "applicant_user_id": uuid.uuid4(),
        "status": "SUBMITTED",
        "claimed_by": uuid.uuid4(),
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 1,
    }

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="approve",
            actor_id=uuid.uuid4(),
            actor_role="admin",
        )

    assert exc.value.status_code == 409
    assert "not in review" in exc.value.detail


@pytest.mark.asyncio
async def test_transition_case_requires_current_claim_holder():
    conn = make_conn()

    actor_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": uuid.uuid4(),
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 1,
    }

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="approve",
            actor_id=actor_id,
            actor_role="admin",
        )

    assert exc.value.status_code == 409
    assert "do not hold" in exc.value.detail


@pytest.mark.asyncio
async def test_transition_case_rejects_expired_claim():
    conn = make_conn()

    actor_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) - timedelta(minutes=1),
        "row_version": 1,
    }

    conn.fetchval.return_value = False

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="approve",
            actor_id=actor_id,
            actor_role="admin",
        )

    assert exc.value.status_code == 409
    assert "expired" in exc.value.detail


@pytest.mark.asyncio
async def test_transition_case_rejects_disallowed_transition():
    conn = make_conn()

    actor_id = uuid.uuid4()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 1,
    }

    conn.fetchval.return_value = True

    with pytest.raises(HTTPException) as exc:
        await v.transition_case(
            conn,
            case_id=uuid.uuid4(),
            action="suspend",
            actor_id=actor_id,
            actor_role="admin",
            reason="Suspicious activity",
        )

    assert exc.value.status_code == 409
    assert "Transition is not allowed" in exc.value.detail


# ============================================================
# transition_case — successful transitions
# ============================================================

@pytest.mark.asyncio
async def test_transition_case_approve_organizer():
    conn = make_conn()

    case_id = uuid.uuid4()
    actor_id = uuid.uuid4()

    original = {
        "id": case_id,
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 1,
    }

    updated = {
        "id": case_id,
        "case_type": "ORGANIZER",
        "subject_id": original["subject_id"],
        "applicant_user_id": original["applicant_user_id"],
        "status": "APPROVED",
        "decided_by": actor_id,
        "decided_at": datetime.now(timezone.utc),
        "decision_reason": "Approved",
        "row_version": 2,
    }

    conn.fetchrow.side_effect = [original, updated]
    conn.fetchval.return_value = True

    result = await v.transition_case(
        conn,
        case_id=case_id,
        action="approve",
        actor_id=actor_id,
        actor_role="admin",
        reason="Approved",
    )

    assert result["status"] == "APPROVED"
    assert result["row_version"] == 2

    # log_action is the final execute call.
    assert conn.execute.await_count == 1


@pytest.mark.asyncio
async def test_transition_case_approve_venue_updates_venue_status():
    conn = make_conn()

    case_id = uuid.uuid4()
    actor_id = uuid.uuid4()
    venue_id = uuid.uuid4()

    original = {
        "id": case_id,
        "case_type": "VENUE",
        "subject_id": venue_id,
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 3,
    }

    updated = {
        "id": case_id,
        "case_type": "VENUE",
        "subject_id": venue_id,
        "applicant_user_id": original["applicant_user_id"],
        "status": "APPROVED",
        "decided_by": actor_id,
        "decided_at": datetime.now(timezone.utc),
        "decision_reason": "Approved",
        "row_version": 4,
    }

    conn.fetchrow.side_effect = [original, updated]
    conn.fetchval.return_value = True

    result = await v.transition_case(
        conn,
        case_id=case_id,
        action="approve",
        actor_id=actor_id,
        actor_role="admin",
        reason="Approved",
    )

    assert result["status"] == "APPROVED"

    assert conn.execute.await_count == 2

    venue_update = conn.execute.await_args_list[0].args[0]
    assert "UPDATE public.venues" in venue_update


# ============================================================
# claim_case — validation
# ============================================================

@pytest.mark.asyncio
async def test_claim_case_rejects_invalid_duration():
    conn = make_conn()

    for minutes in (0, 61):
        with pytest.raises(HTTPException) as exc:
            await v.claim_case(
                conn,
                case_id=uuid.uuid4(),
                actor_id=uuid.uuid4(),
                actor_role="admin",
                claim_minutes=minutes,
            )

        assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_claim_case_not_found():
    conn = make_conn()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await v.claim_case(
            conn,
            case_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            actor_role="admin",
        )

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_claim_case_rejects_non_claimable_status():
    conn = make_conn()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "status": "APPROVED",
        "claimed_by": None,
        "claim_expires_at": None,
        "row_version": 1,
    }

    with pytest.raises(HTTPException) as exc:
        await v.claim_case(
            conn,
            case_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            actor_role="admin",
        )

    assert exc.value.status_code == 409
    assert "not claimable" in exc.value.detail


@pytest.mark.asyncio
async def test_claim_case_rejects_active_existing_claim():
    conn = make_conn()

    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": uuid.uuid4(),
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "row_version": 1,
    }

    conn.fetchval.return_value = True

    with pytest.raises(HTTPException) as exc:
        await v.claim_case(
            conn,
            case_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            actor_role="admin",
        )

    assert exc.value.status_code == 409
    assert "already claimed" in exc.value.detail


# ============================================================
# claim_case — successful paths
# ============================================================

@pytest.mark.asyncio
async def test_claim_case_success_for_organizer():
    conn = make_conn()

    case_id = uuid.uuid4()
    actor_id = uuid.uuid4()

    original = {
        "id": case_id,
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "status": "SUBMITTED",
        "claimed_by": None,
        "claim_expires_at": None,
        "row_version": 1,
    }

    claimed = {
        "id": case_id,
        "case_type": "ORGANIZER",
        "subject_id": original["subject_id"],
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=15),
        "row_version": 2,
    }

    conn.fetchrow.side_effect = [original, claimed]

    result = await v.claim_case(
        conn,
        case_id=case_id,
        actor_id=actor_id,
        actor_role="admin",
    )

    assert result["status"] == "IN_REVIEW"
    assert result["claimed_by"] == actor_id
    assert conn.execute.await_count == 1


@pytest.mark.asyncio
async def test_claim_case_success_for_venue_updates_venue():
    conn = make_conn()

    case_id = uuid.uuid4()
    actor_id = uuid.uuid4()
    venue_id = uuid.uuid4()

    original = {
        "id": case_id,
        "case_type": "VENUE",
        "subject_id": venue_id,
        "status": "SUBMITTED",
        "claimed_by": None,
        "claim_expires_at": None,
        "row_version": 1,
    }

    claimed = {
        "id": case_id,
        "case_type": "VENUE",
        "subject_id": venue_id,
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=15),
        "row_version": 2,
    }

    conn.fetchrow.side_effect = [original, claimed]

    result = await v.claim_case(
        conn,
        case_id=case_id,
        actor_id=actor_id,
        actor_role="admin",
    )

    assert result["status"] == "IN_REVIEW"
    assert conn.execute.await_count == 2

    venue_update = conn.execute.await_args_list[0].args[0]
    assert "UPDATE public.venues" in venue_update

@pytest.mark.asyncio
async def test_claim_case_allows_expired_existing_claim():
    conn = make_conn()

    case_id = uuid.uuid4()
    actor_id = uuid.uuid4()

    original = {
        "id": case_id,
        "case_type": "ORGANIZER",
        "subject_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": uuid.uuid4(),
        "claim_expires_at": datetime.now(timezone.utc) - timedelta(minutes=15),
        "row_version": 1,
    }

    claimed = {
        "id": case_id,
        "case_type": "ORGANIZER",
        "subject_id": original["subject_id"],
        "status": "IN_REVIEW",
        "claimed_by": actor_id,
        "claim_expires_at": datetime.now(timezone.utc) + timedelta(minutes=15),
        "row_version": 2,
    }

    conn.fetchrow.side_effect = [original, claimed]

    # Existing claim has expired, so claiming should be allowed.
    conn.fetchval.return_value = False

    result = await v.claim_case(
        conn,
        case_id=case_id,
        actor_id=actor_id,
        actor_role="admin",
    )

    assert result["status"] == "IN_REVIEW"
    assert result["claimed_by"] == actor_id
    conn.fetchval.assert_awaited_once()