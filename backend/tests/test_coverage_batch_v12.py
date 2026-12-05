import asyncio
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from routers import bookings, profile, recommendations, tickets
from services import payment_audit, payment_recovery


USER_ID = str(uuid.uuid4())
SHOW_ID = str(uuid.uuid4())
BOOKING_ID = str(uuid.uuid4())


# ---------------------------------------------------------------------------
# bookings.py additive coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_booking_accept_terms_not_found_and_hash_mismatch():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=[None])

    with pytest.raises(HTTPException) as exc:
        await bookings.accept_terms(
            BOOKING_ID,
            bookings.AcceptTermsRequest(terms_hash="h", terms_text="text"),
            current_user={"id": USER_ID},
            conn=conn,
        )
    assert exc.value.status_code == 404

    booking = {"id": BOOKING_ID, "show_id": SHOW_ID, "user_id": USER_ID}
    conn.fetchrow = AsyncMock(side_effect=[booking, {"show_terms": "new terms", "event_terms": None}])
    with pytest.raises(HTTPException) as exc:
        await bookings.accept_terms(
            BOOKING_ID,
            bookings.AcceptTermsRequest(terms_hash="wrong", terms_text="text"),
            current_user={"id": USER_ID},
            conn=conn,
        )
    assert exc.value.status_code == 409
    assert "changed" in exc.value.detail


@pytest.mark.asyncio
async def test_booking_accept_terms_happy_path(monkeypatch):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"id": BOOKING_ID, "show_id": SHOW_ID, "user_id": USER_ID},
            {"show_terms": "Terms", "event_terms": None},
        ]
    )
    acceptance = {
        "id": uuid.uuid4(),
        "accepted_at": datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc),
        "terms_hash": "expected-hash",
    }
    record = AsyncMock(return_value=acceptance)
    monkeypatch.setattr(bookings, "record_terms_acceptance", record)
    monkeypatch.setattr(bookings, "resolve_show_terms", lambda *_: ("Terms", "expected-hash", "Terms"))

    result = await bookings.accept_terms(
        BOOKING_ID,
        bookings.AcceptTermsRequest(terms_hash="expected-hash", terms_text="Terms"),
        current_user={"id": USER_ID},
        conn=conn,
    )
    assert result["status"] == "accepted"
    assert result["acceptance_id"] == str(acceptance["id"])
    assert result["terms_hash"] == "expected-hash"
    record.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_booking_zone_not_found_and_missing_inventory():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.transaction = MagicMock(return_value=AsyncMock())

    req = bookings.CreateBookingRequest(show_id=SHOW_ID, zone_id=str(uuid.uuid4()), zone_quantity=2)
    with pytest.raises(HTTPException) as exc:
        await bookings.create_booking(req, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"id": uuid.uuid4(), "name": "VIP", "price": 100}
    conn.execute = AsyncMock(return_value="UPDATE 0")
    with pytest.raises(HTTPException) as exc:
        await bookings.create_booking(req, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_create_booking_seat_errors_and_terms_acceptance(monkeypatch):
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.transaction = MagicMock(return_value=AsyncMock())

    req = bookings.CreateBookingRequest(show_id=SHOW_ID, seat_ids=[str(uuid.uuid4())])
    with pytest.raises(HTTPException) as exc:
        await bookings.create_booking(req, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 400

    seat_id = uuid.uuid4()
    conn.fetch.return_value = [{"id": seat_id, "price": 250, "status": "available", "locked_by": None}]
    req = bookings.CreateBookingRequest(show_id=SHOW_ID, seat_ids=[str(seat_id)])
    with pytest.raises(HTTPException) as exc:
        await bookings.create_booking(req, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 409

    conn.fetch.return_value = [{"id": seat_id, "price": 250, "status": "locked", "locked_by": uuid.UUID(USER_ID)}]
    conn.fetchval = AsyncMock(return_value=uuid.uuid4())
    conn.execute = AsyncMock(return_value="OK")
    record = AsyncMock()
    monkeypatch.setattr(bookings, "record_terms_acceptance", record)
    monkeypatch.setattr(
        bookings,
        "_price_with_coupon",
        AsyncMock(
            return_value=(None, None, bookings.Decimal("250.00"), bookings.Decimal("0"), bookings.Decimal("250.00"))
        ),
    )
    req = bookings.CreateBookingRequest(
        show_id=SHOW_ID,
        seat_ids=[str(seat_id)],
        terms_accepted=True,
        terms_hash="h",
        terms_text="Terms",
    )
    result = await bookings.create_booking(req, current_user={"id": USER_ID}, conn=conn)
    assert result["total_amount"] == 250.0
    record.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_booking_not_found_and_json_seats_and_list_bookings():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await bookings.get_booking(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 404

    row = {"id": BOOKING_ID, "seats_info": [json.dumps({"seat_number": 1}), {"seat_number": 2}, None]}
    conn.fetchrow.return_value = row
    result = await bookings.get_booking(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert result["seats_info"] == [{"seat_number": 1}, {"seat_number": 2}]

    conn.fetch = AsyncMock(return_value=[{"id": BOOKING_ID, "status": "confirmed"}])
    listed = await bookings.list_my_bookings(current_user={"id": USER_ID}, conn=conn)
    assert listed[0]["id"] == BOOKING_ID
    assert listed[0]["status"] == "confirmed"
    assert listed[0]["refund_status"] == "not_applicable"
    assert listed[0]["refund_status_label"] == "No refund"


# ---------------------------------------------------------------------------
# tickets.py additive coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ticket_confirm_generation_not_found_and_unpaid():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await tickets.confirm_and_generate_ticket(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"id": BOOKING_ID, "status": "pending"}
    with pytest.raises(HTTPException) as exc:
        await tickets.confirm_and_generate_ticket(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_ticket_confirm_existing_and_new_ticket_with_nonfatal_email(monkeypatch):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {
                "id": BOOKING_ID,
                "status": "confirmed",
                "show_id": SHOW_ID,
                "event_title": "Movie",
                "venue_name": "Venue",
                "city": "Ahmedabad",
                "screen_name": "Audi 1",
                "start_time": datetime(2026, 12, 3, 18, 0),
                "total_amount": 500,
                "user_name": "User",
                "user_email": "u@example.com",
            },
            {"id": uuid.uuid4()},
        ]
    )
    result = await tickets.confirm_and_generate_ticket(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert result["message"] == "Ticket already generated"

    conn.fetchrow = AsyncMock(
        side_effect=[
            {
                "id": BOOKING_ID,
                "status": "confirmed",
                "show_id": SHOW_ID,
                "event_title": "Movie",
                "venue_name": "Venue",
                "city": "Ahmedabad",
                "screen_name": "Audi 1",
                "start_time": datetime(2026, 12, 3, 18, 0),
                "total_amount": 500,
                "user_name": "User",
                "user_email": "u@example.com",
            },
            None,
        ]
    )
    conn.fetchval = AsyncMock(return_value=uuid.uuid4())
    conn.fetch = AsyncMock(return_value=[{"row_label": "A", "seat_number": 1, "seat_type": "regular", "price": 250}])
    monkeypatch.setattr(tickets.transfers, "zones_left_on_booking", AsyncMock(return_value=[]))
    monkeypatch.setattr(tickets, "generate_qr_bytes", lambda _: "QR")
    monkeypatch.setattr(tickets, "send_ticket_email", AsyncMock(side_effect=RuntimeError("smtp down")))
    result = await tickets.confirm_and_generate_ticket(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert result["message"] == "Ticket generated and emailed"


@pytest.mark.asyncio
async def test_ticket_pdf_not_found_unpaid_and_success(monkeypatch):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await tickets.download_ticket_pdf(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"id": BOOKING_ID, "status": "pending"}
    with pytest.raises(HTTPException) as exc:
        await tickets.download_ticket_pdf(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 403

    conn.fetchrow.return_value = {
        "id": BOOKING_ID,
        "status": "confirmed",
        "event_title": "Movie",
        "venue_name": "Venue",
        "screen_name": "Audi",
        "start_time": datetime(2026, 12, 3, 18, 0),
        "total_amount": 500,
        "user_name": "User",
    }
    conn.fetch = AsyncMock(return_value=[{"row_label": "A", "seat_number": 1, "seat_type": "regular", "price": 250}])
    monkeypatch.setattr(tickets.transfers, "zones_left_on_booking", AsyncMock(return_value=[]))
    monkeypatch.setattr(tickets, "generate_qr_bytes", lambda _: "QR")
    monkeypatch.setattr(tickets, "build_ticket_pdf", lambda data: b"PDF")
    response = await tickets.download_ticket_pdf(BOOKING_ID, current_user={"id": USER_ID}, conn=conn)
    assert response.media_type == "application/pdf"
    assert "ticket_" in response.headers["content-disposition"]


@pytest.mark.asyncio
async def test_ticket_verify_invalid_missing_used_cancelled_and_valid():
    conn = MagicMock()
    assert await tickets.verify_ticket("not-a-uuid", conn=conn) == {
        "valid": False,
        "message": "Invalid ticket ID format",
    }

    conn.fetchrow = AsyncMock(return_value=None)
    assert await tickets.verify_ticket(BOOKING_ID, conn=conn) == {"valid": False, "message": "Ticket not found"}

    conn.fetchrow.return_value = {"status": "used", "is_used": True}
    used = await tickets.verify_ticket(BOOKING_ID, conn=conn)
    assert used["valid"] is False and "already" in used["message"]

    conn.fetchrow.return_value = {"status": "cancelled", "is_used": False}
    cancelled = await tickets.verify_ticket(BOOKING_ID, conn=conn)
    assert cancelled["valid"] is False and "cancelled" in cancelled["message"]

    conn.fetchrow.return_value = {"status": "valid", "is_used": False}
    valid = await tickets.verify_ticket(BOOKING_ID, conn=conn)
    assert valid["valid"] is True and "ready" in valid["message"]


# ---------------------------------------------------------------------------
# profile.py additive 2FA coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_profile_request_otp_not_found_and_state_guards(monkeypatch):
    user = {"id": USER_ID, "roles": ["critic"]}
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    body = profile.TwoFARequestOtpBody(purpose="critic_2fa_enable")
    with pytest.raises(HTTPException) as exc:
        await profile.request_2fa_otp(body, current_user=user, conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"email": "u@example.com", "name": "User", "is_2fa_enabled": True}
    with pytest.raises(HTTPException) as exc:
        await profile.request_2fa_otp(body, current_user=user, conn=conn)
    assert exc.value.status_code == 400

    conn.fetchrow.return_value = {"email": "u@example.com", "name": "User", "is_2fa_enabled": False}
    body = profile.TwoFARequestOtpBody(purpose="critic_2fa_disable")
    with pytest.raises(HTTPException) as exc:
        await profile.request_2fa_otp(body, current_user=user, conn=conn)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_profile_request_otp_email_failure_and_success(monkeypatch):
    user = {"id": USER_ID, "roles": ["critic"]}
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"email": "u@example.com", "name": "User", "is_2fa_enabled": False})
    monkeypatch.setattr(profile, "issue_otp", AsyncMock(return_value="123456"))
    monkeypatch.setattr(profile, "send_otp_email", AsyncMock(side_effect=OSError("smtp")))

    body = profile.TwoFARequestOtpBody(purpose="critic_2fa_enable")
    with pytest.raises(HTTPException) as exc:
        await profile.request_2fa_otp(body, current_user=user, conn=conn)
    assert exc.value.status_code == 503

    monkeypatch.setattr(profile, "send_otp_email", AsyncMock())
    result = await profile.request_2fa_otp(body, current_user=user, conn=conn)
    assert result["sent"] is True
    assert result["email"] == "u@example.com"


@pytest.mark.asyncio
async def test_profile_verify_otp_invalid_and_all_three_success_paths(monkeypatch):
    user = {"id": USER_ID, "roles": ["critic"]}
    conn = MagicMock()
    monkeypatch.setattr(profile, "verify_otp", AsyncMock(return_value=False))

    with pytest.raises(HTTPException) as exc:
        await profile.verify_2fa_otp(
            profile.TwoFAVerifyOtpBody(code="123456", purpose="critic_2fa_enable"),
            current_user=user,
            conn=conn,
        )
    assert exc.value.status_code == 400

    monkeypatch.setattr(profile, "verify_otp", AsyncMock(return_value=True))
    verified_at = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    for purpose, enabled in [
        ("critic_2fa_enable", True),
        ("critic_2fa_disable", False),
        ("critic_2fa_challenge", False),
    ]:
        conn.fetchrow = AsyncMock(return_value={"is_2fa_enabled": enabled, "twofa_verified_at": verified_at})
        result = await profile.verify_2fa_otp(
            profile.TwoFAVerifyOtpBody(code="123456", purpose=purpose),
            current_user=user,
            conn=conn,
        )
        assert result["verified"] is True
        assert result["is_2fa_enabled"] is enabled
        assert result["session_verified"] is True


# ---------------------------------------------------------------------------
# recommendations.py additive coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_recommendations_location_validation_and_public_helpers(monkeypatch):
    with pytest.raises(HTTPException) as exc:
        recommendations._location(10.0, None, "bad")
    assert exc.value.status_code == 400

    assert recommendations._location(None, None, "bad")[2] == recommendations.DEFAULT_RADIUS_KM

    conn = MagicMock()
    monkeypatch.setattr(recommendations.rec, "build", AsyncMock(return_value={"ok": True}))
    monkeypatch.setattr(recommendations, "get_optional_user", AsyncMock(return_value=None))
    result = await recommendations.get_recommendations(lat=10.0, lng=20.0, radius_km=15.0, auth=None, conn=conn)
    assert result == {"ok": True}

    monkeypatch.setattr(recommendations.rec, "load_candidates", AsyncMock(return_value=[{"event_id": "x"}]))
    monkeypatch.setattr(recommendations.rec, "trending", AsyncMock(return_value=[{"event_id": "x"}]))
    monkeypatch.setattr(recommendations.rec, "card", lambda x: {"event_id": x["event_id"]})
    result = await recommendations.get_trending(lat=None, lng=None, radius_km=10, conn=conn)
    assert result == {"trending": [{"event_id": "x"}]}


@pytest.mark.asyncio
async def test_recommendations_view_preferences_and_options(monkeypatch):
    conn = MagicMock()
    with pytest.raises(HTTPException) as exc:
        await recommendations.record_event_view("bad-id", current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 404

    monkeypatch.setattr(recommendations.rec, "record_view", AsyncMock(return_value=False))
    with pytest.raises(HTTPException) as exc:
        await recommendations.record_event_view(str(uuid.uuid4()), current_user={"id": USER_ID}, conn=conn)
    assert exc.value.status_code == 404

    monkeypatch.setattr(recommendations.rec, "record_view", AsyncMock(return_value=True))
    assert await recommendations.record_event_view(str(uuid.uuid4()), current_user={"id": USER_ID}, conn=conn) == {
        "recorded": True
    }

    monkeypatch.setattr(recommendations.rec, "get_preferences", AsyncMock(return_value={"genres": ["Drama"]}))
    assert await recommendations.get_my_preferences(current_user={"id": USER_ID}, conn=conn) == {"genres": ["Drama"]}

    save = AsyncMock(return_value={"saved": True})
    monkeypatch.setattr(recommendations.rec, "save_preferences", save)
    body = recommendations.PreferencesBody(genres=["Drama"], artists=["A"], cities=["Mumbai"])
    assert await recommendations.update_my_preferences(body, current_user={"id": USER_ID}, conn=conn) == {"saved": True}
    save.assert_awaited_once_with(conn, USER_ID, ["Drama"], ["A"], ["Mumbai"])

    monkeypatch.setattr(recommendations.rec, "preference_options", AsyncMock(return_value={"genres": ["Drama"]}))
    assert await recommendations.get_preference_options(conn=conn) == {"genres": ["Drama"]}


# ---------------------------------------------------------------------------
# payment_audit.py additive coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_audit_get_writer_pool_and_insert(monkeypatch):
    payment_audit._writer_pool = None
    fake_pool = MagicMock()
    fake_create_pool = AsyncMock(return_value=fake_pool)

    import asyncpg

    monkeypatch.setattr(asyncpg, "create_pool", fake_create_pool)
    monkeypatch.setattr(
        "database._parse_database_url", lambda: {"host": "db", "user": "u", "password": "p", "database": "d"}
    )
    monkeypatch.setattr("database._get_ssl_context", lambda: "SSL")

    pool = await payment_audit._get_writer_pool()
    assert pool is fake_pool
    fake_create_pool.assert_awaited_once()

    conn = MagicMock()
    conn.executemany = AsyncMock()
    event = payment_audit.AuditEvent(operation="test", request={"email": "x"})
    await payment_audit._insert(conn, [event])
    conn.executemany.assert_awaited_once()


@pytest.mark.asyncio
async def test_payment_audit_queue_full_and_close_warning(monkeypatch, caplog):
    # Reload the module so this test uses a fresh copy of the production
    # function/globals. Then patch the exact globals referenced by _write()
    # through the function's __globals__ mapping. This avoids any stale-module
    # or imported-module alias state from other coverage tests.
    import importlib

    pa = importlib.reload(payment_audit)
    write_globals = pa._write.__globals__

    class QueueThatIsFull:
        def put_nowait(self, event):
            raise asyncio.QueueFull

    class ActiveWorker:
        def done(self):
            return False

        def get_loop(self):
            return write_globals["asyncio"].get_running_loop()

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(write_globals["asyncio"], "get_running_loop", lambda: loop)
    write_globals["_queue"] = QueueThatIsFull()
    write_globals["_worker"] = ActiveWorker()

    error = MagicMock()
    monkeypatch.setattr(write_globals["logger"], "error", error)

    await pa._write(pa.AuditEvent(operation="dropped"))

    error.assert_called_once_with("Payment audit queue full; dropping %s", "dropped")

    class Pool:
        def __init__(self):
            self.closed = False

        async def close(self):
            self.closed = True

    pool = Pool()
    write_globals["_writer_pool"] = pool

    async def bad_flush(timeout=10):
        raise RuntimeError("timeout")

    monkeypatch.setattr(pa, "flush", bad_flush)
    worker = MagicMock()
    worker.cancel = MagicMock()
    write_globals["_worker"] = worker

    with caplog.at_level("WARNING", logger=write_globals["logger"].name):
        await pa.close()

    assert "still queued" in caplog.text
    assert pool.closed is True
    assert write_globals["_queue"] is None


# ---------------------------------------------------------------------------
# payment_recovery.py additive coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_recovery_run_payment_recovery_starts_all_workers(monkeypatch):
    calls = []

    async def fake_action(*args):
        calls.append(args)
        return False

    monkeypatch.setattr(payment_recovery, "process_webhook", fake_action)
    monkeypatch.setattr(payment_recovery, "expire_no_order", fake_action)
    monkeypatch.setattr(payment_recovery, "recover_one_order", fake_action)
    monkeypatch.setattr(payment_recovery, "deliver_one_ticket_email", fake_action)

    async def stop_sleep(_):
        raise RuntimeError("stop worker")

    monkeypatch.setattr(payment_recovery.asyncio, "sleep", stop_sleep)

    pool = MagicMock()
    with pytest.raises(ExceptionGroup) as exc:
        await payment_recovery.run_payment_recovery(pool, AsyncMock())

    assert any(isinstance(e, RuntimeError) and str(e) == "stop worker" for e in exc.value.exceptions)
    assert len(calls) >= 4


@pytest.mark.asyncio
async def test_payment_recovery_retry_seconds_caps():
    assert payment_recovery._retry_seconds(0) == 5
    assert payment_recovery._retry_seconds(6) == 300
    assert payment_recovery._retry_seconds(20) == 300
