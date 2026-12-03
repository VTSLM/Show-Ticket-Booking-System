import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from routers import verification_admin as v


def user(*roles):
    return {"id": str(uuid.uuid4()), "roles": list(roles)}


def tx_conn():
    conn = MagicMock()
    conn.fetch = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()
    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=None)
    tx.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = tx
    return conn


@pytest.mark.asyncio
async def test_list_queue_applies_pagination_and_returns_total():
    conn = tx_conn()
    rows = [{"id": uuid.uuid4(), "status": "SUBMITTED"}]
    conn.fetch.return_value = rows
    conn.fetchval.return_value = 7

    result = await v.list_queue(
        status="SUBMITTED", case_type="VENUE", page=2, page_size=10,
        _=user("verification_reviewer"), conn=conn
    )

    assert result == {"items": rows, "page": 2, "page_size": 10, "total": 7}
    assert conn.fetch.await_args.args[-2:] == (10, 10)
    assert conn.fetchval.await_args.args[-2:] == ("SUBMITTED", "VENUE")


@pytest.mark.asyncio
async def test_claim_uses_platform_admin_role_when_present(monkeypatch):
    conn = tx_conn()
    expected = {"claimed": True}
    claim = AsyncMock(return_value=expected)
    monkeypatch.setattr(v, "claim_case", claim)
    case_id = uuid.uuid4()
    actor = uuid.uuid4()

    result = await v.claim(
        case_id, current_user={"id": str(actor), "roles": ["verification_reviewer", "platform_admin"]},
        conn=conn
    )

    assert result == expected
    claim.assert_awaited_once_with(
        conn, case_id=case_id, actor_id=actor, actor_role="platform_admin"
    )


@pytest.mark.asyncio
async def test_release_rejects_missing_case_and_wrong_claim():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await v.release(uuid.uuid4(), current_user=user("verification_reviewer"), conn=conn)
    assert exc.value.status_code == 404

    actor = uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": uuid.uuid4(), "status": "SUBMITTED",
        "claimed_by": actor, "row_version": 1,
    }
    with pytest.raises(HTTPException) as exc:
        await v.release(uuid.uuid4(), current_user={"id": str(uuid.uuid4()), "roles": ["verification_reviewer"]}, conn=conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_release_clears_claim_and_logs_action(monkeypatch):
    conn = tx_conn()
    actor = uuid.uuid4()
    case_id = uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": case_id, "status": "IN_REVIEW",
        "claimed_by": actor, "row_version": 4,
    }
    log = AsyncMock()
    monkeypatch.setattr(v, "log_action", log)

    result = await v.release(
        case_id, current_user={"id": str(actor), "roles": ["verification_reviewer"]}, conn=conn
    )

    assert result == {"id": str(case_id), "released": True}
    assert "claimed_by = NULL" in conn.execute.await_args.args[0]
    log.assert_awaited_once()


@pytest.mark.asyncio
async def test_decide_delegates_to_transition_case(monkeypatch):
    conn = tx_conn()
    transition = AsyncMock(return_value={"status": "approved"})
    monkeypatch.setattr(v, "transition_case", transition)
    case_id = uuid.uuid4()
    actor = uuid.uuid4()
    body = v.DecisionBody(action="approve", reason="Looks good", expected_version=3)

    result = await v.decide(
        case_id, body, current_user={"id": str(actor), "roles": ["platform_admin"]}, conn=conn
    )

    assert result == {"status": "approved"}
    transition.assert_awaited_once_with(
        conn, case_id=case_id, action="approve", actor_id=actor,
        actor_role="platform_admin", reason="Looks good", expected_version=3
    )


@pytest.mark.asyncio
async def test_list_audit_log_returns_rows_and_pagination():
    conn = tx_conn()
    rows = [{"id": uuid.uuid4(), "action": "approve"}]
    conn.fetch.return_value = rows
    case_id = uuid.uuid4()

    result = await v.list_audit_log(
        entity_type="verification_case", entity_id=case_id,
        page=3, page_size=20, _=user("platform_admin"), conn=conn
    )

    assert result == {"items": rows, "page": 3, "page_size": 20}
    assert conn.fetch.await_args.args[-2:] == (20, 40)


def test_decision_body_validates_action_and_version():
    with pytest.raises(Exception):
        v.DecisionBody(action="bad", expected_version=1)
    with pytest.raises(Exception):
        v.DecisionBody(action="approve", expected_version=0)
