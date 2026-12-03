"""Unit tests for routers.auth.register.

Run from the backend project root:
    pytest -q tests/test_registration.py
"""

import asyncio
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from routers import auth


class FakeConn:
    """Minimal asyncpg-like connection used by the registration endpoint."""

    def __init__(self, fetchrow_results=None, fetchval_results=None):
        self.fetchrow_results = list(fetchrow_results or [])
        self.fetchval_results = list(fetchval_results or [])
        self.fetchrow_calls = []
        self.fetchval_calls = []
        self.execute_calls = []

    async def fetchrow(self, query, *args):
        self.fetchrow_calls.append((query, args))
        return self.fetchrow_results.pop(0) if self.fetchrow_results else None

    async def fetchval(self, query, *args):
        self.fetchval_calls.append((query, args))
        return self.fetchval_results.pop(0) if self.fetchval_results else None

    async def execute(self, query, *args):
        self.execute_calls.append((query, args))
        return "OK"


def run(coro):
    return asyncio.run(coro)


def valid_request(**overrides):
    data = {
        "id_token": "firebase-token",
        "name": "Test User",
        "email": "test@example.com",
        "phone": "9876543210",
        "birthdate": date(2000, 1, 1),
        "role": "customer",
    }
    data.update(overrides)
    return auth.RegisterRequest(**data)


def test_register_customer_success():
    """Valid customer registration creates an active account."""
    conn = FakeConn(
        fetchrow_results=[None],
        fetchval_results=["user-123", "role-customer"],
    )

    with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-123"}):
        result = run(auth.register(valid_request(role="customer"), conn))

    assert result.message == "Registration successful"
    assert result.user_id == "user-123"
    assert result.status == "active"

    assert len(conn.fetchval_calls) == 2
    assert len(conn.execute_calls) == 1

    insert_args = conn.fetchval_calls[0][1]
    assert insert_args[0] == "fb-123"
    assert insert_args[5] == "active"


def test_register_manager_is_created_inactive():
    """Manager registration is accepted but requires admin approval."""
    conn = FakeConn(
        fetchrow_results=[None],
        fetchval_results=["manager-123", "role-manager"],
    )

    with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-manager"}):
        result = run(auth.register(valid_request(role="manager"), conn))

    assert result.message == "Registration submitted. Awaiting admin approval."
    assert result.status == "inactive"
    assert result.user_id == "manager-123"

    assert conn.fetchval_calls[0][1][5] == "inactive"


def test_register_admin_is_created_active():
    """Admin is a valid registration role and receives active status."""
    conn = FakeConn(
        fetchrow_results=[None],
        fetchval_results=["admin-123", "role-admin"],
    )

    with patch.dict("os.environ", {"ADMIN_INVITE_CODE": "TEST-ADMIN-CODE"}):
        with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-admin"}):
            result = run(
                auth.register(
                    valid_request(role="admin", invite_code="TEST-ADMIN-CODE"),
                    conn,
                )
            )

    assert result.message == "Registration successful"
    assert result.status == "active"


def test_register_rejects_invalid_firebase_token():
    """Invalid Firebase credentials are rejected before database access."""
    conn = FakeConn()

    with patch.object(
        auth,
        "verify_firebase_token",
        side_effect=Exception("Firebase rejected token"),
    ):
        with pytest.raises(HTTPException) as exc:
            run(auth.register(valid_request(), conn))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid Firebase token"
    assert conn.fetchrow_calls == []
    assert conn.fetchval_calls == []
    assert conn.execute_calls == []


def test_register_rejects_future_birthdate():
    """A birthdate later than today is rejected."""
    conn = FakeConn()
    request = valid_request(birthdate=date.today() + timedelta(days=1))

    with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-123"}):
        with pytest.raises(HTTPException) as exc:
            run(auth.register(request, conn))

    assert exc.value.status_code == 400
    assert exc.value.detail == "Birthdate cannot be in the future"
    assert conn.fetchrow_calls == []


@pytest.mark.parametrize("role", ["guest", "user", "organizer", "SUPERADMIN", ""])
def test_register_rejects_invalid_role(role):
    """Only customer, manager, and admin are accepted registration roles."""
    conn = FakeConn()

    with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-123"}):
        with pytest.raises(HTTPException) as exc:
            run(auth.register(valid_request(role=role), conn))

    assert exc.value.status_code == 400
    assert exc.value.detail == "Role must be customer or manager"
    assert conn.fetchrow_calls == []


def test_register_rejects_already_registered_user():
    """An existing Firebase UID cannot register a second application."""
    conn = FakeConn(
        fetchrow_results=[{"id": "existing-user", "status": "active"}]
    )

    with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-existing"}):
        with pytest.raises(HTTPException) as exc:
            run(auth.register(valid_request(), conn))

    assert exc.value.status_code == 409
    assert exc.value.detail == "User already registered"
    assert conn.fetchval_calls == []
    assert conn.execute_calls == []


def test_register_creates_missing_role_before_linking_user():
    """If the role does not exist, the endpoint seeds roles and retries the lookup."""
    conn = FakeConn(
        fetchrow_results=[None],
        fetchval_results=["user-456", None, "role-manager"],
    )

    with patch.object(auth, "verify_firebase_token", return_value={"uid": "fb-manager"}):
        result = run(auth.register(valid_request(role="manager"), conn))

    assert result.status == "inactive"
    assert len(conn.fetchval_calls) == 3
    assert len(conn.execute_calls) == 2

    role_seed_sql = conn.execute_calls[0][0]
    assert "INSERT INTO roles" in role_seed_sql
    assert "ON CONFLICT (code) DO NOTHING" in role_seed_sql

    assert conn.execute_calls[1][1] == ("user-456", "role-manager")
