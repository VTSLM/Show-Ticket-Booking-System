import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import HTTPException

from routers.profile import (
    TwoFARequestOtpBody,
    TwoFAVerifyOtpBody,
    get_2fa_status,
    request_2fa_otp,
    verify_2fa_otp,
)
from routers.reviews import submit_review, update_critic_list
from schemas.reviews import CreateReviewRequest, CriticListUpdate
from services.otp_email_service import (
    generate_otp,
    hash_otp,
    issue_otp,
    require_critic_2fa_verified,
    verify_otp,
)


def _user(role="critic", is_2fa_enabled=False, twofa_verified_at=None):
    return {
        "id": str(uuid.uuid4()),
        "name": f"Test {role.capitalize()}",
        "email": f"{role}@ticketflow.test",
        "roles": [role] if role else [],
        "is_verified": True,
        "publication": "Cinema Journal",
        "avatar_url": None,
        "bio": "Critic bio",
        "is_2fa_enabled": is_2fa_enabled,
        "twofa_verified_at": twofa_verified_at,
    }


def _conn():
    conn = AsyncMock()
    @asynccontextmanager
    async def _tx():
        yield
    conn.transaction = _tx
    return conn


def test_generate_otp_format():
    for _ in range(20):
        code = generate_otp()
        assert len(code) == 6
        assert code.isdigit()


@pytest.mark.asyncio
async def test_issue_and_verify_otp_success_and_replay_rejected():
    conn = _conn()
    uid = uuid.uuid4()

    code = await issue_otp(conn, uid, "critic_2fa_enable", ttl_minutes=10)
    assert len(code) == 6
    assert conn.execute.call_count == 2  # invalidate previous + insert new

    expected_hash = hash_otp(uid, code)
    conn.fetchrow.side_effect = [
        {
            "id": uuid.uuid4(),
            "code_hash": expected_hash,
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        {"id": uuid.uuid4()},  # atomic UPDATE ... RETURNING id
    ]
    assert await verify_otp(conn, uid, code, "critic_2fa_enable") is True

    # Replay: UPDATE returns None (already consumed) or fetchrow returns None
    conn.fetchrow.side_effect = [None]
    assert await verify_otp(conn, uid, code, "critic_2fa_enable") is False


@pytest.mark.asyncio
async def test_verify_otp_rejects_expired_and_wrong_code():
    conn = _conn()
    uid = uuid.uuid4()
    real_hash = hash_otp(uid, "123456")

    # Expired code
    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "code_hash": real_hash,
        "expires_at": datetime.now(timezone.utc) - timedelta(minutes=1),
    }
    assert await verify_otp(conn, uid, "123456", "critic_2fa_enable") is False

    # Wrong code
    conn.fetchrow.return_value = {
        "id": uuid.uuid4(),
        "code_hash": real_hash,
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    assert await verify_otp(conn, uid, "654321", "critic_2fa_enable") is False

    # Non-numeric / bad length
    assert await verify_otp(conn, uid, "abc123", "critic_2fa_enable") is False


@pytest.mark.asyncio
async def test_request_and_verify_2fa_requires_critic_role():
    conn = _conn()
    customer = _user("customer")
    with pytest.raises(HTTPException) as exc:
        await request_2fa_otp(
            body=TwoFARequestOtpBody(purpose="critic_2fa_enable"),
            current_user=customer,
            conn=conn,
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        await verify_2fa_otp(
            body=TwoFAVerifyOtpBody(code="123456", purpose="critic_2fa_enable"),
            current_user=customer,
            conn=conn,
        )
    assert exc2.value.status_code == 403


@pytest.mark.asyncio
async def test_request_and_verify_2fa_enable_flow():
    conn = _conn()
    critic = _user("critic")
    now = datetime.now(timezone.utc)

    conn.fetchrow.return_value = {
        "email": critic["email"],
        "name": critic["name"],
        "is_2fa_enabled": False,
    }

    with patch("routers.profile.send_otp_email", new_callable=AsyncMock) as mock_send:
        res = await request_2fa_otp(
            body=TwoFARequestOtpBody(purpose="critic_2fa_enable"),
            current_user=critic,
            conn=conn,
        )
        assert res["sent"] is True
        assert res["email"] == critic["email"]
        mock_send.assert_awaited_once()
        sent_code = mock_send.call_args.kwargs["otp_code"]

    # Now verify with that sent code
    conn.fetchrow.side_effect = [
        {
            "id": uuid.uuid4(),
            "code_hash": hash_otp(critic["id"], sent_code),
            "expires_at": now + timedelta(minutes=10),
        },
        {"id": uuid.uuid4()},
        {"is_2fa_enabled": True, "twofa_verified_at": now},
    ]
    verify_res = await verify_2fa_otp(
        body=TwoFAVerifyOtpBody(code=sent_code, purpose="critic_2fa_enable"),
        current_user=critic,
        conn=conn,
    )
    assert verify_res["verified"] is True
    assert verify_res["is_2fa_enabled"] is True
    assert verify_res["session_verified"] is True


@pytest.mark.asyncio
async def test_get_2fa_status():
    conn = _conn()
    critic = _user("critic")
    now = datetime.now(timezone.utc)
    conn.fetchrow.return_value = {"is_2fa_enabled": True, "twofa_verified_at": now}
    res = await get_2fa_status(current_user=critic, conn=conn)
    assert res["is_2fa_enabled"] is True
    assert res["session_verified"] is True
    assert res["is_critic"] is True


@pytest.mark.asyncio
async def test_publishing_blocked_when_critic_2fa_session_stale():
    conn = _conn()
    stale_time = datetime.now(timezone.utc) - timedelta(hours=24)
    critic = _user("critic", is_2fa_enabled=True, twofa_verified_at=stale_time)

    # Helper check
    with pytest.raises(HTTPException) as exc:
        require_critic_2fa_verified(critic)
    assert exc.value.status_code == 403

    # Publishing a review requires fresh 2FA
    conn.fetchrow.return_value = {"id": str(uuid.uuid4())}
    req = CreateReviewRequest(
        event_id=uuid.uuid4(),
        rating=8.5,
        headline="Thoughtful drama",
        content="An engaging character study with resonant themes and strong ensemble acting.",
        is_draft=False,
    )
    with pytest.raises(HTTPException) as exc_rev:
        await submit_review(body=req, current_user=critic, conn=conn)
    assert exc_rev.value.status_code == 403
    assert "Two-factor authentication" in exc_rev.value.detail

    # Publishing a ranked list also requires fresh 2FA
    list_id = uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": list_id,
        "user_id": critic["id"],
        "title": "Best of 2026",
        "description": None,
        "is_published": False,
        "published_at": None,
    }
    with pytest.raises(HTTPException) as exc_list:
        await update_critic_list(
            list_id=list_id,
            body=CriticListUpdate(is_published=True),
            current_user=critic,
            conn=conn,
        )
    assert exc_list.value.status_code == 403
    assert "Two-factor authentication" in exc_list.value.detail
