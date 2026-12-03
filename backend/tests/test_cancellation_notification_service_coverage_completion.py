import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import cancellation_notification_service as cns


class ImmediateLoop:
    async def run_in_executor(self, executor, func):
        func()
        return None


class FakeSMTP:
    instances = []
    raise_on_enter = False

    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.logged_in = None
        self.sent = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        if self.raise_on_enter:
            raise RuntimeError("SMTP unavailable")
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def login(self, user, password):
        self.logged_in = (user, password)

    def send_message(self, msg):
        self.sent.append(msg)


@pytest.fixture
def smtp_env(monkeypatch):
    FakeSMTP.instances.clear()
    FakeSMTP.raise_on_enter = False
    fake_smtplib = SimpleNamespace(SMTP_SSL=FakeSMTP)
    monkeypatch.setitem(sys.modules, "smtplib", fake_smtplib)
    monkeypatch.setattr(cns, "asyncio", SimpleNamespace(
        get_event_loop=lambda: ImmediateLoop()
    ))
    monkeypatch.setattr(cns, "GMAIL_USER", "sender@example.com")

    import config
    monkeypatch.setattr(config, "GMAIL_APP_PASSWORD", "app-password", raising=False)
    return FakeSMTP


@pytest.mark.asyncio
async def test_create_notification_inserts_json_and_returns_string_id():
    conn = AsyncMock()
    conn.fetchval.return_value = "notif-123"

    result = await cns.create_notification(
        conn,
        "user-123",
        "booking_cancelled",
        {"booking_id": "b1", "refund": 100.5},
    )

    assert result == "notif-123"
    conn.fetchval.assert_awaited_once()
    args = conn.fetchval.await_args.args
    assert "INSERT INTO notifications" in args[0]
    assert args[1] == "user-123"
    assert args[2] == "booking_cancelled"
    assert args[3] == '{"booking_id": "b1", "refund": 100.5}'


@pytest.mark.asyncio
async def test_notify_admins_creates_notification_for_every_active_admin(monkeypatch):
    conn = AsyncMock()
    conn.fetch.return_value = [
        {"id": "admin-1", "email": "a@example.com"},
        {"id": "admin-2", "email": "b@example.com"},
    ]
    create_mock = AsyncMock(side_effect=["n1", "n2"])
    monkeypatch.setattr(cns, "create_notification", create_mock)

    result = await cns.notify_admins(conn, "refund_failed", {"booking_id": "b1"})

    assert result is None
    conn.fetch.assert_awaited_once()
    assert create_mock.await_args_list[0].args == (
        conn, "admin-1", "refund_failed", {"booking_id": "b1"}
    )
    assert create_mock.await_args_list[1].args == (
        conn, "admin-2", "refund_failed", {"booking_id": "b1"}
    )


@pytest.mark.asyncio
async def test_notify_admins_handles_no_admins(monkeypatch):
    conn = AsyncMock()
    conn.fetch.return_value = []
    create_mock = AsyncMock()
    monkeypatch.setattr(cns, "create_notification", create_mock)

    assert await cns.notify_admins(conn, "event", {}) is None
    create_mock.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "gmail_user,user_email",
    [
        ("", "user@example.com"),
        ("sender@example.com", ""),
    ],
)
async def test_send_cancellation_email_skips_when_email_configuration_missing(
    monkeypatch, gmail_user, user_email
):
    monkeypatch.setattr(cns, "GMAIL_USER", gmail_user)
    called = False

    async def fail_if_called(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(cns.asyncio, "get_event_loop", fail_if_called)

    await cns.send_cancellation_email(
        user_email,
        "Vatsal",
        "booking-123",
        "Movie Night",
        "PVR",
        "2026-12-01 20:00",
        ["A1"],
        500.0,
        50.0,
    )

    assert called is False


@pytest.mark.asyncio
async def test_send_cancellation_email_success_with_seats(smtp_env, monkeypatch):
    await cns.send_cancellation_email(
        "user@example.com",
        "Vatsal",
        "booking-123",
        "Movie Night",
        "PVR Cinema",
        "2026-12-01 20:00",
        ["A1", "A2"],
        450.0,
        50.0,
    )

    smtp = smtp_env.instances[0]
    assert (smtp.host, smtp.port) == ("smtp.gmail.com", 465)
    assert smtp.logged_in == ("sender@example.com", "app-password")
    assert len(smtp.sent) == 1
    msg = smtp.sent[0]
    assert msg["From"] == "sender@example.com"
    assert msg["To"] == "user@example.com"
    assert msg["Subject"] == "Booking Cancellation Confirmed - Movie Night"
    body = msg.get_payload()[0].get_payload(decode=True).decode()
    assert "A1, A2" in body
    assert "₹50.00" in body
    assert "₹450.00" in body


@pytest.mark.asyncio
async def test_send_cancellation_email_success_with_general_admission(smtp_env):
    await cns.send_cancellation_email(
        "user@example.com",
        "User",
        "booking-999",
        "Concert",
        "Arena",
        "2026-12-02 19:00",
        [],
        1000.0,
        0.0,
    )

    body = smtp_env.instances[0].sent[0].get_payload()[0].get_payload(decode=True).decode()
    assert "General Admission" in body


@pytest.mark.asyncio
async def test_send_cancellation_email_swallows_smtp_exception(smtp_env, capsys):
    smtp_env.raise_on_enter = True

    await cns.send_cancellation_email(
        "user@example.com",
        "User",
        "booking-123",
        "Movie",
        "Venue",
        "2026-12-01 18:00",
        ["B1"],
        100.0,
        10.0,
    )

    assert "Failed to send cancellation email" in capsys.readouterr().out


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["processed", "successful"])
async def test_send_refund_status_email_success_statuses(smtp_env, status):
    await cns.send_refund_status_email(
        "user@example.com",
        "User",
        "booking-123456789",
        "Movie",
        status,
        500.0,
        "rfnd_123",
    )

    msg = smtp_env.instances[0].sent[0]
    assert msg["Subject"] == f"Refund Update for Booking booking- - {status.capitalize()}"
    body = msg.get_payload()[0].get_payload(decode=True).decode()
    assert "processed successfully" in body
    assert status.upper() in body


@pytest.mark.asyncio
async def test_send_refund_status_email_failed_with_reason(smtp_env):
    await cns.send_refund_status_email(
        "user@example.com",
        "User",
        "booking-12345678",
        "Movie",
        "failed",
        500.0,
        "rfnd_123",
        failure_reason="Insufficient funds",
    )

    msg = smtp_env.instances[0].sent[0]
    body = msg.get_payload()[0].get_payload(decode=True).decode()
    assert "Insufficient funds" in body
    assert "FAILED" in body
    assert "#ff4455" in body


@pytest.mark.asyncio
async def test_send_refund_status_email_failed_without_reason_uses_gateway_error(smtp_env):
    await cns.send_refund_status_email(
        "user@example.com",
        "User",
        "booking-12345678",
        "Movie",
        "failed",
        500.0,
        "rfnd_123",
    )

    body = smtp_env.instances[0].sent[0].get_payload()[0].get_payload(decode=True).decode()
    assert "Gateway error" in body


@pytest.mark.asyncio
async def test_send_refund_status_email_pending_status(smtp_env):
    await cns.send_refund_status_email(
        "user@example.com",
        "User",
        "booking-12345678",
        "Movie",
        "pending",
        500.0,
        "rfnd_123",
    )

    msg = smtp_env.instances[0].sent[0]
    assert msg["Subject"].endswith("Pending")
    body = msg.get_payload()[0].get_payload(decode=True).decode()
    assert "initiated" in body
    assert "rfnd_123" in body
    assert "#ffb300" in body


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "gmail_user,user_email",
    [
        ("", "user@example.com"),
        ("sender@example.com", ""),
    ],
)
async def test_send_refund_status_email_skips_when_configuration_missing(
    monkeypatch, gmail_user, user_email
):
    monkeypatch.setattr(cns, "GMAIL_USER", gmail_user)
    called = False

    async def fail_if_called(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(cns.asyncio, "get_event_loop", fail_if_called)

    await cns.send_refund_status_email(
        user_email,
        "User",
        "booking-123",
        "Movie",
        "pending",
        100.0,
        "rfnd_1",
    )

    assert called is False


@pytest.mark.asyncio
async def test_send_refund_status_email_swallows_smtp_exception(smtp_env, capsys):
    smtp_env.raise_on_enter = True

    await cns.send_refund_status_email(
        "user@example.com",
        "User",
        "booking-123",
        "Movie",
        "pending",
        100.0,
        "rfnd_1",
    )

    assert "Failed to send refund status email" in capsys.readouterr().out
