"""Bulk coverage tests for transfer notification/email/reimbursement paths."""
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import httpx
import pytest

from services import transfer_email_service as email
from services import transfer_notifier as notifier
from services import transfer_reimbursement as reimbursement


REFERENCE = UUID("991b2849-54b7-4088-b13f-3eaf47dc1278")


# ---------------------------------------------------------------------------
# transfer_email_service
# ---------------------------------------------------------------------------


def _transfer(**extra):
    data = {
        "sender_name": "Asha",
        "sender_email": "asha@example.com",
        "recipient_name": "Ravi",
        "recipient_email": "ravi@example.com",
        "event_title": "Hamlet",
        "seats": ["A1", "A2"],
        "start_time": None,
        "venue_name": "Main Hall",
        "city": "Gandhinagar",
        "status": "accepted",
        "booking_id": "booking-123",
        "invited": False,
    }
    data.update(extra)
    return data


def _ticket(**extra):
    data = {
        "event_title": "Hamlet",
        "recipient_name": "Ravi",
        "sender_name": "Asha",
        "recipient_email": "ravi@example.com",
        "qr_data": "TICKETFLOW-T:test",
        "start_time": None,
        "venue_name": "Main Hall",
        "venue_city": "Gandhinagar",
        "user_email": "ravi@example.com",
        "seats": [{"row_label": "A", "seat_number": 1}],
    }
    data.update(extra)
    return data


def test_email_show_line_escapes_and_formats_datetime(monkeypatch):
    monkeypatch.setattr(email, "format_show_datetime", lambda value: "1 Jan 2026 7:00 PM")
    result = email._show_line({"start_time": "x", "venue_name": "A & B", "city": "Gandhinagar"})
    assert result == "1 Jan 2026 7:00 PM · A &amp; B, Gandhinagar"
    assert email._show_line({"start_time": None, "venue_name": None, "city": None}) == ""


def test_build_received_email_covers_invited_and_share(monkeypatch):
    monkeypatch.setattr(email, "FRONTEND_URL", "https://app.example/")
    subject, body = email.build_received_email(_transfer(invited=True, requested_share_paise=125))
    assert subject == "Asha sent you tickets for Hamlet"
    assert "Create a TicketFlow account" in body
    assert "₹1.25" in body
    assert "/tickets/received" in body


def test_build_received_email_without_optional_share(monkeypatch):
    monkeypatch.setattr(email, "FRONTEND_URL", "https://app.example")
    _, body = email.build_received_email(_transfer(invited=False, requested_share_paise=None))
    assert "Accept them to get your own QR code" in body
    assert "Your share is" not in body


@pytest.mark.parametrize(
    "status,word,extra",
    [
        ("accepted", "accepted", "Those seats now have their own QR code"),
        ("declined", "declined", "The seats are back on your booking"),
    ],
)
def test_build_response_email_both_outcomes(status, word, extra):
    subject, body = email.build_response_email(_transfer(status=status))
    assert f"{word} your tickets" in subject
    assert extra in body


def test_build_ticket_ready_email_and_ticket_pdf(monkeypatch):
    monkeypatch.setattr(email, "FRONTEND_URL", "https://app.example")
    subject, body = email.build_ticket_ready_email(_ticket())
    assert subject == "Your TicketFlow ticket - Hamlet"
    assert "A1" in body
    assert "View your tickets" in body

    monkeypatch.setattr(email, "generate_qr_bytes", lambda value: b"QR")
    captured = {}

    def fake_pdf(ticket):
        captured.update(ticket)
        return b"PDF"

    monkeypatch.setattr(email, "build_ticket_pdf", fake_pdf)
    assert email.ticket_pdf(_ticket()) == b"PDF"
    assert captured["qr_b64"] == b"QR"


def test_send_sync_returns_when_smtp_not_configured(monkeypatch):
    monkeypatch.setattr(email, "GMAIL_USER", "")
    monkeypatch.setattr(email, "GMAIL_APP_PASSWORD", "")
    smtp = MagicMock()
    monkeypatch.setattr(email.smtplib, "SMTP_SSL", smtp)
    email._send_sync("ravi@example.com", "Subject", "<p>Body</p>")
    smtp.assert_not_called()


def test_send_sync_builds_message_and_attachment(monkeypatch):
    monkeypatch.setattr(email, "GMAIL_USER", "sender@example.com")
    monkeypatch.setattr(email, "GMAIL_APP_PASSWORD", "app-password")
    smtp = MagicMock()
    context = smtp.return_value.__enter__.return_value
    monkeypatch.setattr(email.smtplib, "SMTP_SSL", smtp)

    email._send_sync("ravi@example.com", "Subject", "<p>Body</p>", b"PDF")

    smtp.assert_called_once_with("smtp.gmail.com", 465, timeout=email.SMTP_TIMEOUT_SECONDS)
    context.login.assert_called_once_with("sender@example.com", "app-password")
    context.sendmail.assert_called_once()
    raw = context.sendmail.call_args.args[2]
    assert "ticketflow_ticket.pdf" in raw
    assert "Subject" in raw


@pytest.mark.asyncio
async def test_send_swallows_executor_failure(monkeypatch, capsys):
    async def fake_executor(*args):
        raise RuntimeError("smtp down")

    loop = MagicMock()
    loop.run_in_executor = fake_executor
    monkeypatch.setattr(email.asyncio, "get_running_loop", lambda: loop)
    await email._send("ravi@example.com", "Subject", "body")
    assert "smtp down" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_public_email_senders_delegate(monkeypatch):
    send = AsyncMock()
    monkeypatch.setattr(email, "_send", send)
    transfer = _transfer()
    await email.send_transfer_received_email(transfer)
    await email.send_transfer_response_email(transfer)
    assert send.await_count == 2
    assert send.await_args_list[0].args[0] == "ravi@example.com"
    assert send.await_args_list[1].args[0] == "asha@example.com"


@pytest.mark.asyncio
async def test_send_ticket_ready_handles_pdf_failure(monkeypatch, capsys):
    monkeypatch.setattr(email, "ticket_pdf", MagicMock(side_effect=RuntimeError("pdf failed")))
    monkeypatch.setattr(email, "_send", AsyncMock())
    await email.send_ticket_ready_email(_ticket())
    assert "pdf failed" in capsys.readouterr().out
    email._send.assert_awaited_once()
    assert email._send.await_args.args[3] is None


# ---------------------------------------------------------------------------
# transfer_reimbursement
# ---------------------------------------------------------------------------


def _credentials(monkeypatch):
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_example")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "test-secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "123456789")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_testfund")


def _mock_client(monkeypatch, response_or_exc):
    def provider(_request):
        if isinstance(response_or_exc, BaseException):
            raise response_or_exc
        return response_or_exc

    real = reimbursement.httpx.Client
    monkeypatch.setattr(
        reimbursement.httpx,
        "Client",
        lambda **kwargs: real(transport=httpx.MockTransport(provider), **kwargs),
    )


def test_reimbursement_rejects_bad_credentials(monkeypatch):
    monkeypatch.delenv("RAZORPAYX_TEST_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAYX_TEST_KEY_SECRET", raising=False)
    with pytest.raises(reimbursement.PayoutTestError, match="test-mode credentials"):
        reimbursement.run_test_payout(REFERENCE, 100)


@pytest.mark.parametrize(
    "account,beneficiary",
    [("abc", "fa_test"), ("123", "bad")],
)
def test_reimbursement_rejects_bad_account_or_beneficiary(monkeypatch, account, beneficiary):
    _credentials(monkeypatch)
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", account)
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", beneficiary)
    with pytest.raises(reimbursement.PayoutTestError, match="account number"):
        reimbursement.run_test_payout(REFERENCE, 100)


def test_reimbursement_rejects_small_amount_and_bad_payout_id(monkeypatch):
    _credentials(monkeypatch)
    with pytest.raises(reimbursement.PayoutTestError, match="at least 100"):
        reimbursement.run_test_payout(REFERENCE, 99)
    with pytest.raises(reimbursement.PayoutTestError, match="valid payout ID"):
        reimbursement.run_test_payout(REFERENCE, 100, "bad-id")


@pytest.mark.parametrize(
    "exc,match",
    [
        (httpx.HTTPStatusError("bad", request=MagicMock(), response=MagicMock(status_code=502)), "HTTP 502"),
        (httpx.ReadTimeout("timeout"), "same reference and amount"),
        (ValueError("bad json"), "same reference and amount"),
    ],
)
def test_reimbursement_provider_errors(monkeypatch, exc, match):
    _credentials(monkeypatch)
    _mock_client(monkeypatch, exc)
    with pytest.raises(reimbursement.PayoutTestError, match=match):
        reimbursement.run_test_payout(REFERENCE, 100)


@pytest.mark.parametrize(
    "payload,match",
    [
        ([], "does not match"),
        ({"fund_account_id": "fa_other"}, "does not match"),
        ({"fund_account_id": "fa_testfund", "amount": 100, "currency": "INR", "reference_id": str(REFERENCE), "id": "bad", "status": "processing"}, "invalid payout ID"),
        ({"fund_account_id": "fa_testfund", "amount": 100, "currency": "INR", "reference_id": str(REFERENCE), "id": "pout_test", "status": ""}, "invalid payout ID"),
    ],
)
def test_reimbursement_rejects_invalid_provider_payload(monkeypatch, payload, match):
    _credentials(monkeypatch)
    _mock_client(monkeypatch, httpx.Response(200, json=payload))
    with pytest.raises(reimbursement.PayoutTestError, match=match):
        reimbursement.run_test_payout(REFERENCE, 100)


# ---------------------------------------------------------------------------
# transfer_notifier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "event,expected",
    [
        ("transfer.received", "sent you tickets"),
        ("transfer.payment_requested", "asked for your share"),
        ("transfer.accepted", "accepted the tickets"),
        ("transfer.declined", "declined the tickets"),
        ("transfer.cancelled", "cancelled the tickets"),
        ("transfer.expired", "has expired"),
        ("transfer.forwarded", "forwarded seats"),
        ("transfer.payment_received", "paid ₹1.00"),
        ("transfer.payment_returned", "₹1.00 test payment is being refunded"),
        ("other", "There is an update on your ticket transfer"),
    ],
)
def test_build_message_covers_all_event_types(event, expected):
    title, text = notifier.build_message(
        event,
        {
            "event_title": "Hamlet",
            "sender_name": "Asha",
            "recipient_name": "Ravi",
            "seats": ["A1"],
            "amount_paise": 100,
        },
    )
    assert expected in text
    assert title


def test_build_message_uses_defaults_and_forwarded_wording():
    _, text = notifier.build_message("transfer.received", {"forwarded": True})
    assert "Someone forwarded you tickets for your show" in text


def test_rupees_invalid_values():
    assert notifier._rupees("not-a-number") == "the amount"
    assert notifier._rupees(None) == "the amount"


@pytest.mark.parametrize(
    "phone,expected",
    [("9876543210", "+919876543210"), ("+91 98765-43210", "+919876543210"), ("12345", None), (None, None)],
)
def test_whatsapp_number_normalizes_common_formats(phone, expected):
    assert notifier.whatsapp_number(phone) == expected


def test_whatsapp_configured(monkeypatch):
    monkeypatch.setattr(notifier, "TWILIO_ACCOUNT_SID", "sid")
    monkeypatch.setattr(notifier, "TWILIO_AUTH_TOKEN", "token")
    monkeypatch.setattr(notifier, "TWILIO_WHATSAPP_FROM", "whatsapp:+1415")
    assert notifier.whatsapp_configured() is True
    monkeypatch.setattr(notifier, "TWILIO_AUTH_TOKEN", "")
    assert notifier.whatsapp_configured() is False


@pytest.mark.asyncio
async def test_send_whatsapp_success_and_provider_error(monkeypatch):
    class Resp:
        status_code = 200

    client = MagicMock()
    client.post = AsyncMock(return_value=Resp())

    class ClientContext:
        async def __aenter__(self):
            return client

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(notifier.httpx, "AsyncClient", lambda **kwargs: ClientContext())
    monkeypatch.setattr(notifier, "TWILIO_WHATSAPP_FROM", "+1415")
    await notifier._send_whatsapp("+919876543210", "hello")
    assert client.post.await_args.kwargs["data"]["To"] == "whatsapp:+919876543210"

    class BadResp:
        status_code = 500

    client.post = AsyncMock(return_value=BadResp())
    with pytest.raises(RuntimeError, match="500"):
        await notifier._send_whatsapp("+919876543210", "hello")


@pytest.mark.asyncio
async def test_send_email_builds_body_and_runs_executor(monkeypatch):
    called = {}

    async def fake_executor(*args):
        called["args"] = args

    loop = MagicMock()
    loop.run_in_executor = fake_executor
    monkeypatch.setattr(notifier.asyncio, "get_running_loop", lambda: loop)
    monkeypatch.setattr(notifier, "FRONTEND_URL", "https://app.example/")
    await notifier._send_email("ravi@example.com", "Ravi", "Title", "Hello <world>")
    assert called["args"][1] == notifier._send_sync
    assert called["args"][2] == "ravi@example.com"
    assert called["args"][3] == "Title"
    assert "Ravi" in called["args"][4]
    assert "/tickets" in called["args"][4]


@pytest.mark.asyncio
async def test_finish_retries_failed_message_until_max_attempts():
    conn = MagicMock()
    conn.execute = AsyncMock()
    await notifier._finish(conn, "delivery", 1, "failed", "oops")
    assert conn.execute.await_args.args[1:] == ("delivery", "pending", "oops")
    await notifier._finish(conn, "delivery", notifier.MAX_ATTEMPTS, "failed", "oops")
    assert conn.execute.await_args.args[1:] == ("delivery", "failed", "oops")


@pytest.mark.asyncio
async def test_deliver_pending_handles_claim_failure(caplog):
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=RuntimeError("db unavailable"))
    assert await notifier.deliver_pending(conn) == 0


@pytest.mark.asyncio
async def test_deliver_pending_skips_missing_notification():
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[{"id": "d1", "notification_id": "n1", "user_id": "u1", "event_name": "x", "channel": "email", "attempts": 1}])
    conn.fetchrow = AsyncMock(return_value=None)
    finish = AsyncMock()
    conn.execute = AsyncMock()
    original = notifier._finish
    notifier._finish = finish
    try:
        assert await notifier.deliver_pending(conn) == 0
    finally:
        notifier._finish = original
    finish.assert_awaited_once_with(conn, "d1", 1, "skipped", "notification or user missing")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "channel,info,event,expected_status,expected_reason",
    [
        ("email", {"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {}}, "transfer.accepted", "skipped", "detailed email sent with the request"),
        ("email", {"name": "R", "email": None, "phone": "9876543210", "payload": {}}, "transfer.cancelled", "skipped", "no email address"),
        ("email", {"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {}}, "transfer.cancelled", "skipped", "email is not configured"),
        ("whatsapp", {"name": "R", "email": "r@example.com", "phone": None, "payload": {}}, "transfer.cancelled", "skipped", "WhatsApp is not configured"),
    ],
)
async def test_deliver_pending_skips_delivery_conditions(monkeypatch, channel, info, event, expected_status, expected_reason):
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[{"id": "d1", "notification_id": "n1", "user_id": "u1", "event_name": event, "channel": channel, "attempts": 1}])
    conn.fetchrow = AsyncMock(return_value=info)
    finish = AsyncMock()
    monkeypatch.setattr(notifier, "_finish", finish)
    monkeypatch.setattr(notifier, "GMAIL_USER", "" if expected_reason == "email is not configured" else "sender")
    monkeypatch.setattr(notifier, "GMAIL_APP_PASSWORD", "" if expected_reason == "email is not configured" else "pw")
    monkeypatch.setattr(notifier, "TWILIO_ACCOUNT_SID", "" if expected_reason == "WhatsApp is not configured" else "sid")
    monkeypatch.setattr(notifier, "TWILIO_AUTH_TOKEN", "" if expected_reason == "WhatsApp is not configured" else "token")
    monkeypatch.setattr(notifier, "TWILIO_WHATSAPP_FROM", "" if expected_reason == "WhatsApp is not configured" else "whatsapp:+1415")
    assert await notifier.deliver_pending(conn) == 0
    finish.assert_awaited_once_with(conn, "d1", 1, expected_status, expected_reason)


@pytest.mark.asyncio
async def test_deliver_pending_sends_email_and_whatsapp(monkeypatch):
    conn = MagicMock()
    rows = [
        {"id": "e1", "notification_id": "n1", "user_id": "u1", "event_name": "transfer.cancelled", "channel": "email", "attempts": 1},
        {"id": "w1", "notification_id": "n2", "user_id": "u1", "event_name": "transfer.payment_received", "channel": "whatsapp", "attempts": 1},
    ]
    conn.fetch = AsyncMock(return_value=rows)
    conn.fetchrow = AsyncMock(side_effect=[
        {"name": "Ravi", "email": "r@example.com", "phone": "9876543210", "payload": {"event_title": "Hamlet", "amount_paise": 100}},
        {"name": "Ravi", "email": "r@example.com", "phone": "9876543210", "payload": '{"event_title":"Hamlet","amount_paise":100}'},
    ])
    monkeypatch.setattr(notifier, "GMAIL_USER", "sender")
    monkeypatch.setattr(notifier, "GMAIL_APP_PASSWORD", "pw")
    monkeypatch.setattr(notifier, "TWILIO_ACCOUNT_SID", "sid")
    monkeypatch.setattr(notifier, "TWILIO_AUTH_TOKEN", "token")
    monkeypatch.setattr(notifier, "TWILIO_WHATSAPP_FROM", "whatsapp:+1415")
    monkeypatch.setattr(notifier, "_send_email", AsyncMock())
    monkeypatch.setattr(notifier, "_send_whatsapp", AsyncMock())
    monkeypatch.setattr(notifier, "_finish", AsyncMock())

    assert await notifier.deliver_pending(conn) == 2
    notifier._send_email.assert_awaited_once()
    notifier._send_whatsapp.assert_awaited_once()


@pytest.mark.asyncio
async def test_deliver_pending_records_send_failure_and_ignores_finish_failure(monkeypatch):
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[{"id": "d1", "notification_id": "n1", "user_id": "u1", "event_name": "transfer.cancelled", "channel": "email", "attempts": 1}])
    conn.fetchrow = AsyncMock(return_value={"name": "R", "email": "r@example.com", "phone": "9876543210", "payload": {}})
    monkeypatch.setattr(notifier, "GMAIL_USER", "sender")
    monkeypatch.setattr(notifier, "GMAIL_APP_PASSWORD", "pw")
    monkeypatch.setattr(notifier, "_send_email", AsyncMock(side_effect=RuntimeError("smtp down")))
    finish = AsyncMock(side_effect=RuntimeError("db down"))
    monkeypatch.setattr(notifier, "_finish", finish)
    assert await notifier.deliver_pending(conn) == 0
    assert finish.await_count == 1


@pytest.mark.asyncio
async def test_deliver_in_background_handles_pool_failure(monkeypatch, caplog):
    fake_db = MagicMock()
    fake_db.get_pool = AsyncMock(side_effect=RuntimeError("pool unavailable"))
    import sys
    monkeypatch.setitem(sys.modules, "database", fake_db)
    await notifier.deliver_in_background()
    assert "Transfer message delivery failed" in caplog.text
