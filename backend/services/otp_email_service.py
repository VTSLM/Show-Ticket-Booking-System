"""
Email OTP Two-Factor Authentication service for verified critic accounts (NFR-12).
"""
import asyncio
import hashlib
import hmac
import html
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import asyncpg
from fastapi import HTTPException

from config import (
    CRITIC_2FA_SESSION_HOURS,
    GMAIL_APP_PASSWORD,
    GMAIL_USER,
    OTP_EXPIRY_MINUTES,
)

SMTP_TIMEOUT_SECONDS = 20

PURPOSE_LABELS = {
    "critic_2fa_enable": "enable two-factor authentication",
    "critic_2fa_disable": "disable two-factor authentication",
    "critic_2fa_challenge": "verify your critic publishing session",
}


def generate_otp() -> str:
    """Return a cryptographically random 6-digit numeric OTP code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(user_id, code: str) -> str:
    """Hash the OTP scoped to the user_id using SHA-256."""
    payload = f"{user_id}:{code.strip()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _send_otp_email_sync(
    user_email: str,
    user_name: str,
    otp_code: str,
    purpose: str,
    ttl_minutes: int,
) -> None:
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        raise RuntimeError("Gmail SMTP credentials are not configured")

    action_label = html.escape(PURPOSE_LABELS.get(purpose, "verify your critic account"))
    safe_name = html.escape(user_name or "Critic")
    safe_code = html.escape(otp_code)

    body_html = f"""
    <html><body style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;">
      <div style="background:#1a1a2e;color:white;padding:20px;text-align:center;border-radius:8px 8px 0 0;">
        <h1 style="margin:0;">TicketFlow Critic Security</h1>
        <p style="margin:4px 0 0;">Email Two-Factor Authentication</p>
      </div>
      <div style="padding:24px;background:#f9f9f9;">
        <p>Hi {safe_name},</p>
        <p>Use the verification code below to {action_label}:</p>
        <div style="background:#1a1a2e;color:#60a5fa;font-size:32px;font-weight:700;
                    letter-spacing:8px;text-align:center;padding:16px;margin:20px 0;
                    border-radius:8px;">{safe_code}</div>
        <p style="color:#555;font-size:13px;">
          This code expires in <strong>{ttl_minutes} minutes</strong> and can only be used once.
          If you did not request this code, please ignore this email.
        </p>
      </div>
      <div style="background:#0f3460;color:#aaa;padding:10px;text-align:center;
                  font-size:12px;border-radius:0 0 8px 8px;">
        TicketFlow — Critic Verification
      </div>
    </body></html>"""

    msg = MIMEMultipart("alternative")
    msg["From"] = GMAIL_USER
    msg["To"] = user_email
    msg["Subject"] = f"TicketFlow Critic 2FA Code: {otp_code}"
    msg.attach(MIMEText(body_html, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
        smtp.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        smtp.sendmail(GMAIL_USER, user_email, msg.as_string())


async def send_otp_email(
    *,
    user_email: str,
    user_name: str,
    otp_code: str,
    purpose: str,
    ttl_minutes: int = OTP_EXPIRY_MINUTES,
) -> None:
    """Send an OTP email asynchronously via thread executor."""
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(
        None,
        _send_otp_email_sync,
        user_email,
        user_name,
        otp_code,
        purpose,
        ttl_minutes,
    )


async def issue_otp(
    conn: asyncpg.Connection,
    user_id,
    purpose: str,
    ttl_minutes: int = OTP_EXPIRY_MINUTES,
) -> str:
    """Invalidate older unused OTPs for this purpose and issue a fresh 6-digit code."""
    code = generate_otp()
    code_hash = hash_otp(user_id, code)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)

    async with conn.transaction():
        await conn.execute(
            """
            UPDATE user_otp_codes
            SET used_at = now()
            WHERE user_id = $1 AND purpose = $2 AND used_at IS NULL
            """,
            user_id,
            purpose,
        )
        await conn.execute(
            """
            INSERT INTO user_otp_codes (user_id, code_hash, purpose, expires_at)
            VALUES ($1, $2, $3, $4)
            """,
            user_id,
            code_hash,
            purpose,
            expires_at,
        )

    return code


async def verify_otp(
    conn: asyncpg.Connection,
    user_id,
    code: str,
    purpose: str,
) -> bool:
    """Validate an unused, unexpired OTP and mark it as consumed atomically."""
    cleaned = code.strip()
    if len(cleaned) != 6 or not cleaned.isdigit():
        return False

    row = await conn.fetchrow(
        """
        SELECT id, code_hash, expires_at
        FROM user_otp_codes
        WHERE user_id = $1 AND purpose = $2 AND used_at IS NULL
        ORDER BY created_at DESC
        LIMIT 1
        """,
        user_id,
        purpose,
    )
    if not row:
        return False

    expires_at = row["expires_at"]
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        return False

    expected_hash = hash_otp(user_id, cleaned)
    if not hmac.compare_digest(row["code_hash"], expected_hash):
        return False

    consumed = await conn.fetchrow(
        """
        UPDATE user_otp_codes
        SET used_at = now()
        WHERE id = $1 AND used_at IS NULL
        RETURNING id
        """,
        row["id"],
    )
    return consumed is not None


def is_2fa_session_fresh(user: dict) -> bool:
    """Return True if the user does not have 2FA enabled or verified within the window."""
    if not user.get("is_2fa_enabled"):
        return True
    verified_at = user.get("twofa_verified_at")
    if not verified_at:
        return False
    if verified_at.tzinfo is None:
        verified_at = verified_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - verified_at) <= timedelta(
        hours=CRITIC_2FA_SESSION_HOURS
    )


def require_critic_2fa_verified(user: dict) -> None:
    """Enforce Email OTP 2FA verification when a critic with 2FA enabled publishes."""
    roles = user.get("roles") or []
    if "critic" not in roles and "admin" not in roles:
        return
    if not is_2fa_session_fresh(user):
        raise HTTPException(
            status_code=403,
            detail=(
                "Two-factor authentication verification required. "
                "Verify your email OTP in your profile before publishing."
            ),
        )
