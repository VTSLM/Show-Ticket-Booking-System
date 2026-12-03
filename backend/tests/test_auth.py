"""Unit tests for routers.auth.verify_token.

These tests isolate the authentication endpoint from Firebase and PostgreSQL:
- Firebase token verification is mocked.
- The database connection is a small fake object.

Place this file at: backend/tests/test_auth.py
Run from the backend directory with: pytest -q tests/test_auth.py
"""

import asyncio
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from routers import auth
from services.age_policy import AGE_RESTRICTION_DETAIL, is_underage


class FakeConn:
    """Minimal asyncpg-like connection used by the endpoint under test."""

    def __init__(self, row=None):
        self.row = row
        self.queries = []

    async def fetchrow(self, query, *args):
        self.queries.append((query, args))
        return self.row


async def call_verify_token(body, conn, decoded=None, firebase_error=None):
    """Call the real endpoint function with its dependencies replaced."""
    if firebase_error is not None:
        def fake_verify(_token):
            raise firebase_error
    else:
        def fake_verify(_token):
            return decoded

    original = auth.verify_firebase_token
    auth.verify_firebase_token = fake_verify
    try:
        return await auth.verify_token(body, conn)
    finally:
        auth.verify_firebase_token = original


def run(coro):
    return asyncio.run(coro)


def test_age_policy_rejects_before_15th_birthday():
    today = date(2026, 12, 3)

    assert is_underage(date(2011, 12, 4), today)


def test_age_policy_allows_on_15th_birthday():
    today = date(2026, 12, 3)

    assert not is_underage(date(2011, 12, 3), today)


def test_register_rejects_underage_before_database_write(monkeypatch):
    conn = FakeConn()
    monkeypatch.setattr(
        auth,
        "verify_firebase_token",
        lambda _token: {"uid": "firebase-underage"},
    )
    request = auth.RegisterRequest(
        id_token="valid-token",
        name="Underage Customer",
        email="underage@example.com",
        birthdate=date.today() - timedelta(days=14 * 365),
    )

    with pytest.raises(HTTPException) as exc:
        run(auth.register(request, conn))

    assert exc.value.status_code == 403
    assert exc.value.detail == AGE_RESTRICTION_DETAIL
    assert conn.queries == []


def test_verify_token_rejects_underage_user():
    conn = FakeConn({
        "id": "underage-1",
        "name": "Underage Customer",
        "email": "underage@example.com",
        "birthdate": date.today() - timedelta(days=14 * 365),
        "status": "active",
        "roles": ["customer"],
    })

    with pytest.raises(HTTPException) as exc:
        run(call_verify_token(
            {"id_token": "underage-token"},
            conn,
            decoded={"uid": "firebase-underage"},
        ))

    assert exc.value.status_code == 403
    assert exc.value.detail == AGE_RESTRICTION_DETAIL
    assert len(conn.queries) == 1


def test_verify_token_valid_active_customer():
    conn = FakeConn({
        "id": "user-1",
        "name": "Test Customer",
        "email": "customer@example.com",
        "birthdate": None,
        "status": "active",
        "roles": ["customer"],
    })

    result = run(call_verify_token(
        {"id_token": "valid-token"},
        conn,
        decoded={"uid": "firebase-customer-1"},
    ))

    assert result["firebase_uid"] == "firebase-customer-1"
    assert result["user"]["status"] == "active"
    assert result["user"]["roles"] == ["customer"]


def test_verify_token_missing_id_token():
    conn = FakeConn()

    with pytest.raises(HTTPException) as exc:
        run(call_verify_token({}, conn, decoded={"uid": "unused"}))

    assert exc.value.status_code == 400
    assert exc.value.detail == "id_token required"


def test_verify_token_invalid_firebase_token():
    conn = FakeConn()

    with pytest.raises(HTTPException) as exc:
        run(call_verify_token(
            {"id_token": "bad-token"},
            conn,
            firebase_error=Exception("Firebase rejected token"),
        ))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid token"


def test_verify_token_firebase_user_not_registered():
    conn = FakeConn(row=None)

    with pytest.raises(HTTPException) as exc:
        run(call_verify_token(
            {"id_token": "valid-token"},
            conn,
            decoded={"uid": "firebase-unknown"},
        ))

    assert exc.value.status_code == 404
    assert exc.value.detail == "User not found. Please register."


def test_verify_token_inactive_manager_is_rejected():
    conn = FakeConn({
        "id": "manager-1",
        "name": "Pending Manager",
        "email": "manager@example.com",
        "birthdate": None,
        "status": "inactive",
        "roles": ["manager"],
    })

    with pytest.raises(HTTPException) as exc:
        run(call_verify_token(
            {"id_token": "manager-token"},
            conn,
            decoded={"uid": "firebase-manager-1"},
        ))

    assert exc.value.status_code == 403
    assert exc.value.detail == "Account pending admin approval"


def test_verify_token_blocked_user_is_rejected():
    conn = FakeConn({
        "id": "blocked-1",
        "name": "Blocked User",
        "email": "blocked@example.com",
        "birthdate": None,
        "status": "blocked",
        "roles": ["customer"],
    })

    with pytest.raises(HTTPException) as exc:
        run(call_verify_token(
            {"id_token": "blocked-token"},
            conn,
            decoded={"uid": "firebase-blocked-1"},
        ))

    assert exc.value.status_code == 403
    assert exc.value.detail == "Account blocked"


def test_verify_token_active_manager_is_allowed():
    conn = FakeConn({
        "id": "manager-2",
        "name": "Approved Manager",
        "email": "approved-manager@example.com",
        "birthdate": None,
        "status": "active",
        "roles": ["manager"],
    })

    result = run(call_verify_token(
        {"id_token": "approved-manager-token"},
        conn,
        decoded={"uid": "firebase-manager-2"},
    ))

    assert result["user"]["status"] == "active"
    assert result["user"]["roles"] == ["manager"]


def test_verify_token_active_admin_is_allowed():
    conn = FakeConn({
        "id": "admin-1",
        "name": "Test Admin",
        "email": "admin@example.com",
        "birthdate": None,
        "status": "active",
        "roles": ["admin"],
    })

    result = run(call_verify_token(
        {"id_token": "admin-token"},
        conn,
        decoded={"uid": "firebase-admin-1"},
    ))

    assert result["user"]["roles"] == ["admin"]
    assert result["user"]["status"] == "active"


@pytest.mark.asyncio
async def test_register_sessions_and_admin_approval_routes(monkeypatch):
    from datetime import date, timedelta
    from unittest.mock import AsyncMock, patch
    from types import SimpleNamespace
    from contextlib import asynccontextmanager
    import uuid
    from routers.auth import (
        ApproveUserRequest,
        RegisterRequest,
        get_me,
        get_session_policy,
        list_pending,
        process_approval,
        register,
        session_heartbeat,
        session_logout,
    )

    conn = AsyncMock()

    @asynccontextmanager
    async def _tx():
        yield

    conn.transaction = _tx

    def _req_body(**kw):
        defaults = dict(
            id_token="tok", name="Asha", email="a@t.com",
            phone="9999999999", birthdate=date(2000, 1, 1), role="customer",
        )
        defaults.update(kw)
        return RegisterRequest(**defaults)

    # Bad firebase token -> 401
    with patch("routers.auth.verify_firebase_token", side_effect=RuntimeError("bad")):
        with pytest.raises(HTTPException) as exc_401:
            await register(_req_body(), conn=conn)
    assert exc_401.value.status_code == 401

    # Future birthdate -> 400
    with patch("routers.auth.verify_firebase_token", return_value={"uid": "u1"}):
        with pytest.raises(HTTPException) as exc_bd:
            await register(_req_body(birthdate=date.today() + timedelta(days=1)), conn=conn)
        assert exc_bd.value.status_code == 400

        # Invalid admin invite code -> 403
        monkeypatch.setenv("ADMIN_INVITE_CODE", "SECRET")
        with pytest.raises(HTTPException) as exc_inv:
            await register(_req_body(role="admin", invite_code="WRONG"), conn=conn)
        assert exc_inv.value.status_code == 403

        # Unsupported role -> 400
        with pytest.raises(HTTPException) as exc_role:
            await register(_req_body(role="critic"), conn=conn)
        assert exc_role.value.status_code == 400

        # Already registered -> 409
        conn.fetchrow.return_value = {"id": "1", "status": "active"}
        with pytest.raises(HTTPException) as exc_dup:
            await register(_req_body(), conn=conn)
        assert exc_dup.value.status_code == 409

        # Customer happy path with missing role auto-seed fallback
        uid = uuid.uuid4()
        conn.fetchrow.return_value = None
        conn.fetchval.side_effect = [uid, None, 10]
        cust_res = await register(_req_body(role="customer"), conn=conn)
        assert cust_res.status == "active" and "successful" in cust_res.message

        # Manager pending approval path
        conn.fetchval.side_effect = [uid, 11]
        mgr_res = await register(_req_body(role="manager"), conn=conn)
        assert mgr_res.status == "inactive" and "admin approval" in mgr_res.message

    # session_heartbeat: 400 when missing, 401 when expired, active when valid
    fake_req_no_hdr = SimpleNamespace(headers={})
    with pytest.raises(HTTPException) as exc_hb400:
        await session_heartbeat(fake_req_no_hdr, body=None, current_user={"id": uid}, conn=conn)
    assert exc_hb400.value.status_code == 400

    with patch("services.session_service.heartbeat_session", new=AsyncMock(return_value=(False, "Expired", None))):
        with pytest.raises(HTTPException) as exc_hb401:
            await session_heartbeat(fake_req_no_hdr, body={"session_id": "s1"}, current_user={"id": uid}, conn=conn)
    assert exc_hb401.value.status_code == 401

    fake_req_hdr = SimpleNamespace(headers={"x-session-id": "s1"})
    with patch("services.session_service.heartbeat_session", new=AsyncMock(return_value=(True, "ok", {"id": "s1"}))):
        hb_ok = await session_heartbeat(fake_req_hdr, body=None, current_user={"id": uid}, conn=conn)
    assert hb_ok == {"status": "active", "session": {"id": "s1"}}

    # session_logout calls revoke_session when session_id present
    with patch("services.session_service.revoke_session", new=AsyncMock(return_value=True)) as rev_mock:
        lo_ok = await session_logout(fake_req_hdr, body=None, conn=conn)
    assert lo_ok == {"status": "logged_out"} and rev_mock.await_count == 1

    # session/policy and /me
    pol = await get_session_policy()
    assert pol["customer_timeout_seconds"] > 0 and pol["warning_lead_seconds"] > 0
    me_user = {"id": "u1", "roles": ["customer"]}
    assert await get_me(me_user) == me_user

    # Admin pending & approval
    conn.fetch.return_value = [{"id": str(uid), "roles": None}]
    assert await list_pending(_={"roles": ["admin"]}, conn=conn) == [{"id": str(uid), "roles": []}]

    with pytest.raises(HTTPException) as exc_app400:
        await process_approval(str(uid), ApproveUserRequest(action="hold"), admin={"id": str(uid)}, conn=conn)
    assert exc_app400.value.status_code == 400

    conn.execute.side_effect = ["UPDATE 0", "UPDATE 1", "UPDATE 1"]
    with pytest.raises(HTTPException) as exc_app404:
        await process_approval(str(uid), ApproveUserRequest(action="approve"), admin={"id": str(uid)}, conn=conn)
    assert exc_app404.value.status_code == 404

    with patch("routers.auth.write_audit", new=AsyncMock()) as aud:
        r_ap = await process_approval(str(uid), ApproveUserRequest(action="approve"), admin={"id": str(uid)}, conn=conn)
        r_rj = await process_approval(str(uid), ApproveUserRequest(action="reject"), admin={"id": str(uid)}, conn=conn)
    assert r_ap == {"message": "User approved"}
    assert r_rj == {"message": "User rejected"}
    assert aud.await_args_list[0].args[3] == "manager_approved"
    assert aud.await_args_list[1].args[3] == "manager_rejected"
