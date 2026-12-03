
import asyncio
import hashlib
import hmac
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import httpx
import pytest
from fastapi import HTTPException

from services import otp_email_service as otp
from services import payment_recovery as recovery
from services import refund_service as refunds
from services import transfer_reimbursement as reimbursement
from routers import notifications


# ---------------------------------------------------------------------------
# OTP email service
# ---------------------------------------------------------------------------

def test_otp_hash_and_generate_are_stable_and_six_digits():
    code = otp.generate_otp()
    assert len(code) == 6 and code.isdigit()
    assert otp.hash_otp("u1", " 123456 ") == otp.hash_otp("u1", "123456")
    assert otp.hash_otp("u1", "123456") != otp.hash_otp("u2", "123456")


def test_send_otp_email_sync_rejects_missing_smtp_credentials():
    with patch.object(otp, "GMAIL_USER", ""), patch.object(otp, "GMAIL_APP_PASSWORD", ""):
        with pytest.raises(RuntimeError, match="Gmail SMTP credentials"):
            otp._send_otp_email_sync("user@example.com", "Alice", "123456", "critic_2fa_enable", 10)


def test_send_otp_email_sync_builds_safe_message_and_sends():
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    with patch.object(otp, "GMAIL_USER", "sender@example.com"), \
         patch.object(otp, "GMAIL_APP_PASSWORD", "app-password"), \
         patch.object(otp.smtplib, "SMTP_SSL", return_value=smtp):
        otp._send_otp_email_sync(
            "user@example.com",
            '<Alice & Co>',
            "<123456>",
            "unknown-purpose",
            7,
        )

    smtp.login.assert_called_once_with("sender@example.com", "app-password")
    smtp.sendmail.assert_called_once()
    args = smtp.sendmail.call_args.args
    assert args[0] == "sender@example.com"
    assert args[1] == "user@example.com"

    # EmailMessage serializes the HTML alternative using base64 transfer
    # encoding. Decode the payload before asserting the escaped HTML.
    from email import policy
    from email.parser import BytesParser

    message = BytesParser(policy=policy.default).parsebytes(args[2].encode())
    html_part = message.get_body(preferencelist=("html",))
    html = html_part.get_content()
    assert "&lt;Alice &amp; Co&gt;" in html
    assert "&lt;123456&gt;" in html
    assert "verify your critic account" in html


@pytest.mark.asyncio
async def test_send_otp_email_uses_executor():
    with patch.object(otp, "_send_otp_email_sync") as sync:
        await otp.send_otp_email(
            user_email="u@example.com",
            user_name="User",
            otp_code="123456",
            purpose="critic_2fa_enable",
            ttl_minutes=9,
        )
        sync.assert_called_once_with(
            "u@example.com", "User", "123456", "critic_2fa_enable", 9
        )


@pytest.mark.asyncio
async def test_verify_otp_handles_naive_expiry_and_consumption():
    conn = AsyncMock()
    uid = uuid.uuid4()
    code = "123456"
    conn.fetchrow.side_effect = [
        {
            "id": uuid.uuid4(),
            "code_hash": otp.hash_otp(uid, code),
            "expires_at": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=5),
        },
        {"id": uuid.uuid4()},
    ]
    assert await otp.verify_otp(conn, uid, code, "critic_2fa_enable") is True
    assert conn.fetchrow.await_count == 2


def test_2fa_session_freshness_covers_disabled_missing_and_naive_timestamps():
    assert otp.is_2fa_session_fresh({"is_2fa_enabled": False}) is True
    assert otp.is_2fa_session_fresh({"is_2fa_enabled": True, "twofa_verified_at": None}) is False

    naive_recent = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    assert otp.is_2fa_session_fresh(
        {"is_2fa_enabled": True, "twofa_verified_at": naive_recent}
    ) is True

    stale = datetime.now(timezone.utc) - timedelta(hours=otp.CRITIC_2FA_SESSION_HOURS + 1)
    assert otp.is_2fa_session_fresh(
        {"is_2fa_enabled": True, "twofa_verified_at": stale}
    ) is False


def test_require_critic_2fa_verified_allows_non_critic_and_blocks_stale_admin():
    otp.require_critic_2fa_verified({"roles": ["customer"], "is_2fa_enabled": True})

    stale_admin = {
        "roles": ["admin"],
        "is_2fa_enabled": True,
        "twofa_verified_at": datetime.now(timezone.utc) - timedelta(hours=otp.CRITIC_2FA_SESSION_HOURS + 1),
    }
    with pytest.raises(HTTPException) as exc:
        otp.require_critic_2fa_verified(stale_admin)
    assert exc.value.status_code == 403


# ---------------------------------------------------------------------------
# Payment recovery
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_queue_webhook_rejects_invalid_entity_and_event_id():
    conn = AsyncMock()
    secret = "secret"
    body = b'{"event":"payment.captured","created_at":0,"payload":{"payment":{"entity":[]}}}'
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    with pytest.raises(HTTPException) as exc:
        await recovery.queue_webhook(conn, body, sig, secret, "event-1")
    assert exc.value.status_code == 400
    assert exc.value.detail == "Invalid payment event"
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_queue_webhook_ignores_unsupported_event():
    conn = AsyncMock()
    secret = "secret"
    body = b'{"event":"payment.authorized","created_at":0,"payload":{"payment":{"entity":{}}}}'
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    # Unsupported events return before payload validation.
    assert await recovery.queue_webhook(conn, body, sig, secret, "event-1") == "ignored"
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_webhook_reraises_when_failure_happens_before_row():
    conn = AsyncMock()

    @asynccontextmanager
    async def tx():
        raise RuntimeError("database unavailable")
        yield

    conn.transaction = tx

    with pytest.raises(RuntimeError, match="database unavailable"):
        await recovery.process_webhook(conn)


@pytest.mark.asyncio
async def test_expire_no_order_rechecks_payment_order_and_releases():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": "booking-1", "show_id": "show-1"}
    conn.fetchval.return_value = False

    @asynccontextmanager
    async def tx():
        yield

    conn.transaction = tx

    with patch.object(recovery, "release_booking", new=AsyncMock()) as release:
        assert await recovery.expire_no_order(conn) is True
        release.assert_awaited_once_with(conn, "booking-1", "show-1")


@pytest.mark.asyncio
async def test_expire_no_order_does_not_release_if_order_exists():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": "booking-1", "show_id": "show-1"}
    conn.fetchval.return_value = True

    @asynccontextmanager
    async def tx():
        yield

    conn.transaction = tx

    with patch.object(recovery, "release_booking", new=AsyncMock()) as release:
        assert await recovery.expire_no_order(conn) is True
        release.assert_not_awaited()


@pytest.mark.asyncio
async def test_recover_one_order_success_and_empty_paths():
    conn = AsyncMock()
    conn.fetchrow.return_value = None
    assert await recovery.recover_one_order(conn) is None

    conn.fetchrow.return_value = {
        "id": "internal-1",
        "razorpay_order_id": "order-1",
        "recovery_attempts": 1,
    }
    with patch.object(recovery, "check_order", new=AsyncMock()) as check:
        assert await recovery.recover_one_order(conn) is None
        check.assert_awaited_once_with(conn, "order-1", expire=True)


@pytest.mark.asyncio
async def test_deliver_one_ticket_email_success_and_failure():
    conn = AsyncMock()
    sender = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "po-1",
        "booking_id": uuid.uuid4(),
        "created_by": uuid.uuid4(),
        "ticket_email_attempts": 0,
    }
    await recovery.deliver_one_ticket_email(conn, sender)
    sender.assert_awaited_once()
    assert "next_ticket_email_at = NULL" in conn.execute.await_args.args[0]

    conn.reset_mock()
    conn.fetchrow.return_value = {
        "id": "po-2",
        "booking_id": uuid.uuid4(),
        "created_by": uuid.uuid4(),
        "ticket_email_attempts": 7,
    }
    sender.side_effect = RuntimeError("mail down")
    await recovery.deliver_one_ticket_email(conn, sender)
    assert conn.execute.await_count == 1
    assert "ticket_email_attempts = $2" in conn.execute.await_args.args[0]


@pytest.mark.asyncio
async def test_retry_seconds_caps_backoff():
    assert recovery._retry_seconds(0) == 5
    assert recovery._retry_seconds(6) == 300
    assert recovery._retry_seconds(99) == 300


# ---------------------------------------------------------------------------
# Refund service
# ---------------------------------------------------------------------------

def test_refund_client_and_test_environment_helpers():
    with patch.object(refunds, "razorpay") as rp:
        client = refunds.get_razorpay_client()
        rp.Client.assert_called_once()
        assert client == rp.Client.return_value

    with patch.object(refunds, "RAZORPAY_KEY_ID", ""), \
         patch.object(refunds, "RAZORPAY_KEY_SECRET", "secret"):
        assert refunds.is_test_environment() is True

    with patch.object(refunds, "RAZORPAY_KEY_ID", "rzp_test_your_key"), \
         patch.object(refunds, "RAZORPAY_KEY_SECRET", "secret"):
        assert refunds.is_test_environment() is True

    with patch.object(refunds, "RAZORPAY_KEY_ID", "rzp_live_real"), \
         patch.object(refunds, "RAZORPAY_KEY_SECRET", "secret"):
        assert refunds.is_test_environment() is False


@pytest.mark.asyncio
async def test_initiate_refund_with_notes_and_pending_audit():
    result = {"id": "rfnd_test", "status": "pending"}
    fake_client = MagicMock()
    fake_client.payment.refund.return_value = result

    with patch.object(refunds.razorpay, "Client", return_value=fake_client), \
         patch.object(refunds, "RAZORPAY_KEY_ID", "key"), \
         patch.object(refunds, "RAZORPAY_KEY_SECRET", "secret"):
        refund_id = await refunds.initiate_razorpay_refund(
            "pay-1", 9000, notes={"booking_id": "booking-1"}
        )

    assert refund_id == "rfnd_test"
    fake_client.payment.refund.assert_called_once()
    _, payload = fake_client.payment.refund.call_args.args[:2]
    assert payload == {"amount": 9000, "notes": {"booking_id": "booking-1"}}


@pytest.mark.asyncio
async def test_refund_and_record_marks_failed_refund_and_booking():
    with patch.object(
        refunds, "initiate_razorpay_refund",
        new=AsyncMock(side_effect=RuntimeError("gateway down")),
    ):
        pool = MagicMock()
        conn = AsyncMock()

        @asynccontextmanager
        async def acquire():
            yield conn

        pool.acquire = acquire

        with patch.object(refunds, "get_pool", new=AsyncMock(return_value=pool)):
            await refunds.refund_and_record(
                "payment-1", "pay-1", 5000,
                refund_row_id="refund-1", booking_id="booking-1"
            )

        assert conn.execute.await_count == 2
        assert "REFUND_FAILED" in conn.execute.await_args_list[1].args[0]


@pytest.mark.asyncio
async def test_refund_and_record_ignores_db_failure_after_gateway_failure():
    with patch.object(
        refunds, "initiate_razorpay_refund",
        new=AsyncMock(side_effect=RuntimeError("gateway down")),
    ):
        pool = MagicMock()
        pool.acquire.side_effect = RuntimeError("pool down")
        with patch.object(refunds, "get_pool", new=AsyncMock(return_value=pool)):
            await refunds.refund_and_record(
                "payment-1", "pay-1", 5000,
                refund_row_id="refund-1", booking_id="booking-1"
            )


@pytest.mark.asyncio
async def test_refund_and_record_success_and_save_failure_are_nonfatal():
    with patch.object(
        refunds, "initiate_razorpay_refund",
        new=AsyncMock(return_value="rfnd-1"),
    ):
        pool = MagicMock()
        conn = AsyncMock()

        @asynccontextmanager
        async def acquire():
            yield conn

        pool.acquire = acquire
        with patch.object(refunds, "get_pool", new=AsyncMock(return_value=pool)):
            await refunds.refund_and_record(
                "payment-1", "pay-1", 5000,
                refund_row_id="refund-1", booking_id="booking-1"
            )
        assert conn.execute.await_count == 2

        conn.execute.side_effect = RuntimeError("write failed")
        await refunds.refund_and_record("payment-1", "pay-1", 5000)


def test_refund_signature_verification_edges():
    assert refunds.verify_razorpay_webhook_signature(b"body", "", "secret") is False
    assert refunds.verify_razorpay_webhook_signature(b"body", "bad", "") is False
    body = b'{"event":"refund.processed"}'
    signature = hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    assert refunds.verify_razorpay_webhook_signature(body, signature, "secret") is True
    assert refunds.verify_razorpay_webhook_signature(body, signature[:-1] + "0", "secret") is False


# ---------------------------------------------------------------------------
# Notifications: malformed JSON branch
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_notifications_malformed_payload_and_zero_unread():
    conn = AsyncMock()
    conn.fetch.return_value = [
        {"id": "n1", "event_name": "x", "payload": "{not-json", "read_at": None, "created_at": None},
        {"id": "n2", "event_name": "y", "payload": {"already": "decoded"}, "read_at": None, "created_at": None},
    ]
    conn.fetchval.return_value = 0

    result = await notifications.get_my_notifications(
        current_user={"id": "user-1"}, conn=conn
    )
    assert result["unread_count"] == 0
    assert result["notifications"][0]["payload"] == {}
    assert result["notifications"][1]["payload"] == {"already": "decoded"}


@pytest.mark.asyncio
async def test_notifications_mark_read_and_mark_all():
    conn = AsyncMock()
    user = {"id": "user-1"}

    assert await notifications.mark_notification_as_read(
        "notification-1", current_user=user, conn=conn
    ) == {"status": "success"}

    assert await notifications.mark_all_notifications_as_read(
        current_user=user, conn=conn
    ) == {"status": "success"}

    assert conn.execute.await_count == 2


# ---------------------------------------------------------------------------
# Transfer reimbursement CLI validation path
# ---------------------------------------------------------------------------

def test_transfer_reimbursement_main_reports_error(monkeypatch):
    monkeypatch.setattr(
        reimbursement,
        "run_test_payout",
        Mock(side_effect=reimbursement.PayoutTestError("boom")),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["transfer_reimbursement", "--reference", str(uuid.uuid4()), "--amount-paise", "100"],
    )

    with pytest.raises(SystemExit) as exc:
        reimbursement.main()
    assert exc.value.code == 1
