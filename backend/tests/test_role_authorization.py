"""Unit tests for shared role authorization in dependencies.py.

Run:
    pytest -q tests/test_role_authorization.py
"""

import asyncio

import pytest
from fastapi import HTTPException

import dependencies


def run(coro):
    return asyncio.run(coro)


def test_require_role_allows_user_with_required_role():
    """A user containing one of the required roles is accepted."""
    checker = dependencies.require_role("admin")

    user = {
        "id": "admin-1",
        "roles": ["admin"],
    }

    result = run(checker(user))

    assert result == user


def test_require_role_rejects_user_without_required_role():
    """A user without any required role receives HTTP 403."""
    checker = dependencies.require_role("admin")

    user = {
        "id": "customer-1",
        "roles": ["customer"],
    }

    with pytest.raises(HTTPException) as exc:
        run(checker(user))

    assert exc.value.status_code == 403
    assert exc.value.detail == "Requires one of roles: ['admin']"


def test_require_role_accepts_any_of_multiple_roles():
    """The checker succeeds when any supplied role matches."""
    checker = dependencies.require_role("admin", "manager")

    user = {
        "id": "manager-1",
        "roles": ["manager"],
    }

    result = run(checker(user))

    assert result == user


def test_require_role_rejects_missing_roles_key():
    """A malformed user without roles is denied rather than accidentally allowed."""
    checker = dependencies.require_role("admin")

    with pytest.raises(HTTPException) as exc:
        run(checker({"id": "user-1"}))

    assert exc.value.status_code == 403
