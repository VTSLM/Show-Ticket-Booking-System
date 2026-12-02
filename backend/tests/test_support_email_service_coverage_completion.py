import asyncio
from unittest.mock import MagicMock, patch
from email import message_from_string

import pytest

import services.support_email_service as svc


class FakeSMTP:
    instances = []

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.logged_in = None
        self.sent = None
        self.entered = False
        self.exited = False
        FakeSMTP.instances.append(self)

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, exc_type, exc, tb):
        self.exited = True
        return False

    def login(self, user, password):
        self.logged_in = (user, password)

    def sendmail(self, sender, recipient, message):
        self.sent = (sender, recipient, message)


@pytest.fixture(autouse=True)
def fake_mail_config(monkeypatch):
    FakeSMTP.instances.clear()
    monkeypatch.setattr(svc, "GMAIL_USER", "ticketflow@example.com")
    monkeypatch.setattr(svc, "GMAIL_APP_PASSWORD", "app-password")
    monkeypatch.setattr(svc.smtplib, "SMTP_SSL", FakeSMTP)


def latest_smtp():
    assert len(FakeSMTP.instances) == 1
    return FakeSMTP.instances[0]


def html_body(smtp):
    parsed = message_from_string(smtp.sent[2])
    return parsed.get_payload(0).get_payload(decode=True).decode("utf-8")


@pytest.mark.parametrize(
    "status, expected_color, expected_label",
    [
        ("open", "#f59e0b", "Open"),
        ("in_progress", "#3b82f6", "In Progress"),
        ("resolved", "#10b981", "Resolved"),
        ("closed", "#6b7280", "Closed"),
        ("unknown", "#6b7280", "unknown"),
    ],
)
def test_reply_email_sync_covers_all_status_branches(
    status, expected_color, expected_label
):
    svc._reply_email_sync(
        "user@example.com",
        "Vatsal",
        "Booking problem",
        "REQ-123",
        "Payment & <failed> > retry",
        status,
    )

    smtp = latest_smtp()
    assert smtp.args == ("smtp.gmail.com", 465)
    assert smtp.kwargs == {"timeout": svc.SMTP_TIMEOUT_SECONDS}
    assert smtp.logged_in == ("ticketflow@example.com", "app-password")
    assert smtp.sent[0] == "ticketflow@example.com"
    assert smtp.sent[1] == "user@example.com"
    assert message_from_string(smtp.sent[2])["Subject"] == "[REQ-123] Reply from support: Booking problem"
    body = html_body(smtp)
    assert "Payment &amp; &lt;failed&gt; &gt; retry" in body
    assert f"background:{expected_color}" in body
    assert f">\n            {expected_label}\n          </span>" in body
    assert smtp.entered and smtp.exited


def test_reply_email_sync_builds_message_with_normal_status_and_fields():
    svc._reply_email_sync(
        "customer@example.com",
        "Alice",
        "Refund",
        "REQ-9",
        "Refund is being processed.",
        "resolved",
    )

    smtp = latest_smtp()
    message = html_body(smtp)
    assert "TicketFlow Support" in message
    assert "Hi Alice" in message
    assert "REQ-9" in message
    assert "Refund is being processed." in message
    assert "View your request" in message
    assert "TicketFlow — DA-IICT IT314 SWE Project" in message


@pytest.mark.parametrize(
    "category, expected_label",
    [
        ("payment", "Payment issue"),
        ("booking", "Booking issue"),
        ("refund", "Refund request"),
        ("account", "Account / login"),
        ("other", "Something else"),
        ("technical", "technical"),
    ],
)
def test_new_ticket_email_sync_covers_all_category_branches(
    category, expected_label
):
    svc._new_ticket_email_sync(
        "admin@example.com",
        "Vatsal",
        "user@example.com",
        "Cannot complete booking",
        "REQ-456",
        category,
        "The payment page says & <error>.",
    )

    smtp = latest_smtp()
    assert smtp.args == ("smtp.gmail.com", 465)
    assert smtp.kwargs == {"timeout": svc.SMTP_TIMEOUT_SECONDS}
    assert smtp.logged_in == ("ticketflow@example.com", "app-password")
    assert smtp.sent[0] == "ticketflow@example.com"
    assert smtp.sent[1] == "admin@example.com"
    message = html_body(smtp)
    assert message_from_string(smtp.sent[2])["Subject"] == "[New Ticket REQ-456] Cannot complete booking"
    assert f"<td style=\"padding:8px;\">{expected_label}</td>" in message
    assert "The payment page says &amp; &lt;error&gt;." in message
    assert "Open in Admin Dashboard" in message
    assert smtp.entered and smtp.exited


def test_new_ticket_email_sync_preview_short_does_not_add_ellipsis():
    preview = "A short support message."
    svc._new_ticket_email_sync(
        "admin@example.com",
        "Alice",
        "alice@example.com",
        "Login",
        "REQ-SHORT",
        "account",
        preview,
    )

    message = html_body(latest_smtp())
    assert preview in message
    assert "A short support message.…" not in message


def test_new_ticket_email_sync_preview_over_500_adds_ellipsis_and_truncates():
    preview = "A" * 501
    svc._new_ticket_email_sync(
        "admin@example.com",
        "Alice",
        "alice@example.com",
        "Long message",
        "REQ-LONG",
        "other",
        preview,
    )

    message = html_body(latest_smtp())
    assert ("A" * 500) + "…" in message
    assert ("A" * 501) not in message


@pytest.mark.asyncio
async def test_send_admin_reply_notification_delegates_to_executor():
    with patch.object(svc, "_reply_email_sync") as sync_mock:
        await svc.send_admin_reply_notification(
            user_email="user@example.com",
            user_name="Vatsal",
            subject="Refund",
            request_number="REQ-1",
            admin_message="Done",
            new_status="closed",
        )

    sync_mock.assert_called_once_with(
        "user@example.com",
        "Vatsal",
        "Refund",
        "REQ-1",
        "Done",
        "closed",
    )


@pytest.mark.asyncio
async def test_send_new_ticket_notification_delegates_to_executor():
    with patch.object(svc, "_new_ticket_email_sync") as sync_mock:
        await svc.send_new_ticket_notification(
            admin_email="admin@example.com",
            user_name="Vatsal",
            user_email="user@example.com",
            subject="Booking",
            request_number="REQ-2",
            category="booking",
            message_preview="Please help.",
        )

    sync_mock.assert_called_once_with(
        "admin@example.com",
        "Vatsal",
        "user@example.com",
        "Booking",
        "REQ-2",
        "booking",
        "Please help.",
    )
