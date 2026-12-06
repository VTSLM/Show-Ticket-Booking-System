import asyncio
import io
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class FakeConn:
    def __init__(self, fetchrow_values=None, fetch_values=None, fetchval_values=None, execute_values=None):
        self.fetchrow_values = list(fetchrow_values or [])
        self.fetch_values = list(fetch_values or [])
        self.fetchval_values = list(fetchval_values or [])
        self.execute_values = list(execute_values or [])
        self.fetchrow = AsyncMock(side_effect=self.fetchrow_values)
        self.fetch = AsyncMock(side_effect=self.fetch_values)
        self.fetchval = AsyncMock(side_effect=self.fetchval_values)

        async def _execute_side_effect(*args, **kwargs):
            if self.execute_values:
                return self.execute_values.pop(0)
            return None

        self.execute = AsyncMock(side_effect=_execute_side_effect)

    @asynccontextmanager
    async def transaction(self):
        yield self


# ---------------------------------------------------------------------------
# Dynamic pricing
# ---------------------------------------------------------------------------
def test_dynamic_pricing_all_branches():
    from services.dynamic_pricing import compute_multiplier, apply_multiplier, pricing_summary

    # Fixed Monday avoids the weekend peak-time adjustment while exercising early-bird.
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    m, reasons = compute_multiplier(
        base, 0, 0, event_type="concert", now=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    )
    assert m == Decimal("0.90")
    assert "Early-bird" in reasons

    m, reasons = compute_multiplier(
        base, 80, 100, event_type="movie", now=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    )
    # +25% high demand, -10% off-peak (Monday 3:30 PM IST)
    assert m == Decimal("1.15")
    assert "High demand" in reasons
    assert "Off-peak" in reasons

    # Exactly 12 hours is outside the production last-minute threshold.
    # Keep this start time naive to exercise timezone normalization deterministically.
    near_now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    near = datetime(2026, 12, 3, 0, 0)
    m, reasons = compute_multiplier(near, 50, 100, now=near_now, event_type="movie")
    assert m == Decimal("1.15")
    assert "Filling fast" in reasons
    assert "Last-minute" in reasons

    # Peak weekend evening in IST.
    friday_evening_utc = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
    m, reasons = compute_multiplier(
        friday_evening_utc, 0, 100, now=friday_evening_utc - timedelta(hours=2), event_type="movie"
    )
    assert "Peak time" in reasons

    # Off-peak weekday daytime movie.
    monday = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)  # 13:30 IST
    m, reasons = compute_multiplier(monday, 0, 100, now=monday - timedelta(hours=1), event_type="movie")
    assert "Off-peak" in reasons

    # Lower clamp.
    m, _ = compute_multiplier(base, 0, 100, event_type="concert")
    assert m >= Decimal("0.80")

    # Upper clamp from demand + last-minute + peak.
    m, reasons = compute_multiplier(
        friday_evening_utc, 100, 100, now=friday_evening_utc - timedelta(hours=1), event_type="movie"
    )
    assert m == Decimal("1.50")

    assert apply_multiplier("99.995", Decimal("1.01")) == Decimal("100.99")
    assert pricing_summary(base, 0, 100, enabled=False) == {
        "dynamic": False,
        "multiplier": Decimal("1"),
        "reasons": [],
        "change_pct": 0,
    }


def test_dynamic_pricing_db_paths():
    from services.dynamic_pricing import get_show_pricing

    conn = FakeConn(fetchrow_values=[None])
    result = asyncio.run(get_show_pricing(conn, "x"))
    assert result["dynamic"] is False

    conn = FakeConn(
        fetchrow_values=[
            {
                "start_time": datetime.now(timezone.utc) + timedelta(days=2),
                "dynamic_pricing": False,
                "event_type": "movie",
                "total_seats": 10,
                "sold_seats": 2,
            }
        ]
    )
    result = asyncio.run(get_show_pricing(conn, "x"))
    assert result["dynamic"] is False

    conn = FakeConn(
        fetchrow_values=[
            {
                "start_time": datetime.now(timezone.utc) + timedelta(hours=1),
                "dynamic_pricing": True,
                "event_type": "movie",
                "total_seats": 10,
                "sold_seats": 8,
            }
        ]
    )
    result = asyncio.run(get_show_pricing(conn, "x"))
    assert result["dynamic"] is True


# ---------------------------------------------------------------------------
# Supabase storage
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_supabase_storage_all_paths(monkeypatch):
    import services.supabase_storage as s

    monkeypatch.setattr(s, "SUPABASE_URL", "https://example.supabase.co/")
    monkeypatch.setattr(s, "SUPABASE_SERVICE_KEY", "secret")

    class Resp:
        def __init__(self, status_code, text="", data=None):
            self.status_code = status_code
            self.text = text
            self._data = data or {}

        def json(self):
            return self._data

    class Client:
        def __init__(self, responses):
            self.responses = iter(responses)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, *args, **kwargs):
            return next(self.responses)

        async def post(self, *args, **kwargs):
            return next(self.responses)

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(200)]))
    assert await s.ensure_bucket_exists("b") is True

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(404, "not found"), Resp(201)]))
    assert await s.ensure_bucket_exists("b") is True

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(404, "not found"), Resp(500, "no")]))
    with pytest.raises(s.StorageError):
        await s.ensure_bucket_exists("b")

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(500, "bad")]))
    with pytest.raises(s.StorageError):
        await s.ensure_bucket_exists("b")

    monkeypatch.setattr(s, "SUPABASE_URL", "")
    assert await s.ensure_bucket_exists("b") is False
    monkeypatch.setattr(s, "SUPABASE_URL", "https://example.supabase.co/")

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(201)]))
    assert await s.upload_file_to_storage("/a/b.pdf", b"x", "application/pdf") == "a/b.pdf"
    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(500, "bad")]))
    with pytest.raises(s.StorageUploadError):
        await s.upload_file_to_storage("a", b"x", "x")

    monkeypatch.setattr(s, "SUPABASE_SERVICE_KEY", "")
    with pytest.raises(s.StorageUploadError):
        await s.upload_file_to_storage("a", b"x", "x")
    monkeypatch.setattr(s, "SUPABASE_SERVICE_KEY", "secret")

    monkeypatch.setattr(
        s.httpx, "AsyncClient", lambda **kw: Client([Resp(200, data={"signedURL": "https://signed.example/x"})])
    )
    result = await s.create_signed_url("/a", 60, "b")
    assert result["signed_url"] == "https://signed.example/x"

    monkeypatch.setattr(
        s.httpx, "AsyncClient", lambda **kw: Client([Resp(200, data={"url": "/storage/v1/object/sign/b/a"})])
    )
    result = await s.create_signed_url("a", 60, "b")
    assert result["signed_url"].endswith("/storage/v1/object/sign/b/a")

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(200, data={"url": "/signed/a"})]))
    result = await s.create_signed_url("a", 60, "b")
    assert result["signed_url"].endswith("/storage/v1/signed/a")

    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(500, "bad")]))
    with pytest.raises(s.StorageSignedUrlError):
        await s.create_signed_url("a", 60, "b")
    monkeypatch.setattr(s.httpx, "AsyncClient", lambda **kw: Client([Resp(200, data={})]))
    with pytest.raises(s.StorageSignedUrlError):
        await s.create_signed_url("a", 60, "b")

    monkeypatch.setattr(s, "SUPABASE_URL", "")
    with pytest.raises(s.StorageSignedUrlError):
        await s.create_signed_url("a")


def test_supabase_headers():
    from services.supabase_storage import _get_storage_headers

    assert _get_storage_headers()["Authorization"].startswith("Bearer ")
    assert _get_storage_headers("application/pdf")["Content-Type"] == "application/pdf"


# ---------------------------------------------------------------------------
# Email service
# ---------------------------------------------------------------------------
def test_email_service_sync_and_async(monkeypatch):
    import services.email_service as e

    pdf = b"PDF"
    monkeypatch.setattr(e, "build_ticket_pdf", lambda data: pdf)
    monkeypatch.setattr(e, "format_show_datetime", lambda x: "formatted")

    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    smtp.__exit__.return_value = False
    monkeypatch.setattr(e.smtplib, "SMTP_SSL", lambda *a, **k: smtp)
    monkeypatch.setattr(e, "GMAIL_USER", "sender@example.com")
    monkeypatch.setattr(e, "GMAIL_APP_PASSWORD", "pw")

    data = {
        "user_email": "u@example.com",
        "user_name": "U",
        "event_title": "Movie",
        "seats": [{"row_label": "A", "seat_number": 1, "seat_type": "premium", "price": "100"}],
        "booking_id": "123456789",
        "start_time": "x",
        "total_amount": 100,
        "venue_name": "V",
        "venue_city": "C",
        "screen_name": "S",
    }
    e._send_email_sync(data)
    smtp.login.assert_called_once()
    smtp.sendmail.assert_called_once()
    asyncio.run(e.send_ticket_email(data))

    monkeypatch.setattr(e, "build_ticket_pdf", lambda data: (_ for _ in ()).throw(Exception("pdf")))
    e._send_email_sync(data)


# ---------------------------------------------------------------------------
# Event images
# ---------------------------------------------------------------------------
def _image_bytes(mode="RGB", fmt="PNG", size=(20, 20)):
    from PIL import Image

    out = io.BytesIO()
    Image.new(mode, size, (255, 0, 0, 128) if "A" in mode else (255, 0, 0)).save(out, fmt)
    return out.getvalue()


def test_event_images_processing(monkeypatch):
    import services.event_images as e

    assert e._headers()["Authorization"].startswith("Bearer ")
    monkeypatch.setattr(e, "SUPABASE_URL", "https://x/")
    monkeypatch.setattr(e, "SUPABASE_SERVICE_KEY", "k")
    assert e._base().endswith("/storage/v1")
    with pytest.raises(e.EventImageError):
        e.process_image(b"x", "bad")
    with pytest.raises(e.EventImageError):
        e.process_image(b"x" * (e.MAX_UPLOAD_BYTES + 1), "poster")
    with pytest.raises(e.EventImageError):
        e.process_image(b"not-image", "poster")
    jpg = e.process_image(_image_bytes("RGB", "JPEG", (300, 300)), "poster")
    assert jpg
    rgba = e.process_image(_image_bytes("RGBA", "PNG", (20, 20)), "backdrop")
    assert rgba

    monkeypatch.setattr(e, "SUPABASE_URL", "")
    with pytest.raises(e.EventImageError):
        e._base()


@pytest.mark.asyncio
async def test_event_images_storage_paths(monkeypatch):
    import services.event_images as e

    monkeypatch.setattr(e, "SUPABASE_URL", "https://x")
    monkeypatch.setattr(e, "SUPABASE_SERVICE_KEY", "k")

    class Resp:
        def __init__(self, code, text=""):
            self.status_code = code
            self.text = text

    class Client:
        def __init__(self, responses):
            self.responses = iter(responses)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def get(self, *a, **k):
            return next(self.responses)

        async def post(self, *a, **k):
            return next(self.responses)

    monkeypatch.setattr(e.httpx, "AsyncClient", lambda **kw: Client([Resp(200), Resp(201)]))
    url = await e.upload_event_image("u", "poster", b"jpeg")
    assert "/object/public/event-images/u/poster-" in url
    monkeypatch.setattr(e.httpx, "AsyncClient", lambda **kw: Client([Resp(404, "missing"), Resp(200), Resp(200)]))
    url = await e.upload_event_image("u", "poster", b"jpeg")
    assert url.startswith("https://x/storage/v1/object/public")
    monkeypatch.setattr(e.httpx, "AsyncClient", lambda **kw: Client([Resp(404, "missing"), Resp(500, "no")]))
    with pytest.raises(e.EventImageError):
        await e.upload_event_image("u", "poster", b"jpeg")
    monkeypatch.setattr(e.httpx, "AsyncClient", lambda **kw: Client([Resp(404, "already exists"), Resp(500, "no")]))
    # bucket creation is accepted when text says already exists; upload then fails
    with pytest.raises(e.EventImageError):
        await e.upload_event_image("u", "poster", b"jpeg")


# ---------------------------------------------------------------------------
# Firebase admin setup
# ---------------------------------------------------------------------------
def test_firebase_setup(monkeypatch):
    import firebase_admin_setup as f

    monkeypatch.setattr(f, "_initialized", False)
    monkeypatch.setattr(f.firebase_admin, "_apps", {})
    monkeypatch.setattr(f.os.path, "exists", lambda p: True)
    monkeypatch.setattr(f.credentials, "Certificate", lambda x: "cred")
    monkeypatch.setattr(f.firebase_admin, "initialize_app", lambda *a, **k: object())
    f.init_firebase()
    assert f._initialized is True

    monkeypatch.setattr(f, "_initialized", False)
    monkeypatch.setattr(f.firebase_admin, "_apps", {})
    monkeypatch.setattr(f.os.path, "exists", lambda p: False)
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", json.dumps({"project_id": "x"}))
    monkeypatch.setattr(f.credentials, "Certificate", lambda x: "cred")
    f.init_firebase()
    assert f._initialized is True

    monkeypatch.setattr(f, "_initialized", False)
    monkeypatch.setattr(f.firebase_admin, "_apps", {})
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.setattr(f._utils, "EmulatorAdminCredentials", lambda: "cred")
    f.init_firebase()
    assert f._initialized is True

    monkeypatch.setattr(f, "_initialized", False)
    monkeypatch.setattr(f.firebase_admin, "_apps", {})
    monkeypatch.setattr(f._utils, "EmulatorAdminCredentials", lambda: (_ for _ in ()).throw(Exception("bad")))
    f.init_firebase()

    with pytest.raises(ValueError):
        f.verify_firebase_token("")
    with pytest.raises(ValueError):
        f.verify_firebase_token(123)
    monkeypatch.setattr(f, "_initialized", False)
    monkeypatch.setattr(f.firebase_admin, "_apps", {})
    monkeypatch.setattr(f, "init_firebase", lambda: None)
    with pytest.raises(ValueError):
        f.verify_firebase_token("token")

    monkeypatch.setattr(f.firebase_admin, "_apps", {"x": object()})
    monkeypatch.setattr(
        f.firebase_auth,
        "verify_id_token",
        lambda token, clock_skew_seconds=5: {"uid": "u", "email": "e", "email_verified": True},
    )
    assert f.verify_firebase_token("token")["uid"] == "u"
    monkeypatch.setattr(f.firebase_auth, "verify_id_token", lambda *a, **k: (_ for _ in ()).throw(Exception("bad")))
    with pytest.raises(ValueError):
        f.verify_firebase_token("token")
    monkeypatch.setattr(f.firebase_auth, "verify_id_token", lambda *a, **k: {})
    with pytest.raises(ValueError):
        f.verify_firebase_token("token")

    monkeypatch.setattr(f, "EMAIL_VERIFICATION_REQUIRED", False, raising=False)
    with patch("config.EMAIL_VERIFICATION_REQUIRED", False):
        assert f.is_email_verified({"email": "x", "email_verified": False}) is True
    with patch("config.EMAIL_VERIFICATION_REQUIRED", True):
        assert f.is_email_verified({}) is True
        assert f.is_email_verified({"email": "x", "email_verified": True}) is True
        assert f.is_email_verified({"email": "x", "email_verified": False}) is False

    monkeypatch.setattr(f.firebase_auth, "revoke_refresh_tokens", MagicMock())
    f.revoke_refresh_tokens("uid")
    f.firebase_auth.revoke_refresh_tokens.assert_called_once_with("uid")


# ---------------------------------------------------------------------------
# Trust tier service
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_trust_tier_rules_and_eligibility():
    from services.trust_tier_service import get_trust_tier_rules, evaluate_payout_eligibility, check_live_show_limit
    from models.verification import VerificationStatus

    conn = FakeConn(
        fetchrow_values=[
            {
                "tier": "TIER_2",
                "max_live_shows": 5,
                "payout_hold_days": 7,
                "rules": '{"instant_payout": true, "ticket_price_limit": 9000}',
                "description": "x",
            }
        ]
    )
    rules = await get_trust_tier_rules(conn, "TIER_2")
    assert rules["rules"]["instant_payout"] is True
    conn = FakeConn(
        fetchrow_values=[
            {"tier": "TIER_2", "max_live_shows": 5, "payout_hold_days": 7, "rules": "bad", "description": "x"}
        ]
    )
    assert (await get_trust_tier_rules(conn))["rules"] == {}
    conn = FakeConn(fetchrow_values=[None])
    assert (await get_trust_tier_rules(conn))["max_live_shows"] == 2

    oid = uuid.uuid4()
    conn = FakeConn(fetchrow_values=[None])
    result = await evaluate_payout_eligibility(conn, oid)
    assert result["eligible"] is False

    prof = {
        "id": oid,
        "user_id": uuid.uuid4(),
        "legal_name": "Org",
        "verification_status": "PENDING",
        "trust_tier": None,
        "suspension_reason": None,
        "user_status": "blocked",
    }
    conn = FakeConn(
        fetchrow_values=[
            prof,
            None,
            {
                "tier": "TIER_1",
                "max_live_shows": 2,
                "payout_hold_days": 14,
                "rules": {"instant_payout": False, "ticket_price_limit": 5000},
                "description": "x",
            },
        ]
    )
    result = await evaluate_payout_eligibility(conn, oid)
    assert result["eligible"] is False and result["bank_account_masked"] is None

    prof["verification_status"] = VerificationStatus.SUSPENDED.value
    prof["user_status"] = "active"
    bank = {"id": uuid.uuid4(), "holder_name": "H", "ifsc": "I", "account_masked": "****", "verified": False}
    conn = FakeConn(
        fetchrow_values=[
            prof,
            bank,
            {
                "tier": "TIER_1",
                "max_live_shows": 2,
                "payout_hold_days": 14,
                "rules": {"instant_payout": True, "ticket_price_limit": 5000},
            },
        ]
    )
    result = await evaluate_payout_eligibility(conn, oid)
    assert result["eligible"] is False and any("suspended" in x for x in result["reasons"])

    prof["verification_status"] = VerificationStatus.APPROVED.value
    bank["verified"] = True
    conn = FakeConn(
        fetchrow_values=[
            prof,
            bank,
            {
                "tier": "TIER_1",
                "max_live_shows": 2,
                "payout_hold_days": 14,
                "rules": {"instant_payout": True, "ticket_price_limit": 5000},
            },
        ]
    )
    result = await evaluate_payout_eligibility(conn, oid)
    assert result["eligible"] is True and result["instant_payout"] is True

    conn = FakeConn(fetchrow_values=[None])
    result = await check_live_show_limit(conn, oid)
    assert result["allowed"] is False

    prof2 = {"id": oid, "user_id": uuid.uuid4(), "verification_status": "APPROVED", "trust_tier": None}
    conn = FakeConn(
        fetchrow_values=[prof2, {"max_live_shows": 2, "payout_hold_days": 14, "rules": {}}], fetchval_values=[1]
    )
    result = await check_live_show_limit(conn, oid)
    assert result["allowed"] is True and result["remaining_slots"] == 1

    conn = FakeConn(
        fetchrow_values=[prof2, {"max_live_shows": 2, "payout_hold_days": 14, "rules": {}}], fetchval_values=[2]
    )
    result = await check_live_show_limit(conn, oid)
    assert result["allowed"] is False


# ---------------------------------------------------------------------------
# Main app / lifecycle
# ---------------------------------------------------------------------------
def test_main_routes():
    import main

    assert main.root()["status"] == "ok"
    assert main.health()["status"] == "healthy"
    assert len(main.app.routes) > 2


@pytest.mark.asyncio
async def test_main_lifespan_and_background_tasks(monkeypatch):
    import main

    monkeypatch.setattr(main, "check_production_settings", lambda: None)
    monkeypatch.setattr(main, "init_firebase", lambda: None)
    monkeypatch.setattr(main, "get_pool", AsyncMock(return_value=MagicMock()))
    monkeypatch.setattr(main, "close_pool", AsyncMock())
    monkeypatch.setattr(main.payment_audit, "close", AsyncMock())

    async def idle(*args, **kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "_cleanup_expired_locks", idle)
    monkeypatch.setattr(main, "_listen_seat_events", idle)
    monkeypatch.setattr(main, "run_payment_recovery", idle)

    async with main.lifespan(main.app):
        pass

    main.close_pool.assert_awaited_once()
    main.payment_audit.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_main_cleanup_error_path(monkeypatch):
    import main

    monkeypatch.setattr(main, "get_pool", AsyncMock(side_effect=Exception("db")))
    task = asyncio.create_task(main._cleanup_expired_locks())
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# ---------------------------------------------------------------------------
# Review helpers + endpoints
# ---------------------------------------------------------------------------
def _review_user(role="customer", uid=None):
    return {
        "id": uid or uuid.uuid4(),
        "name": "User",
        "email": "u@example.com",
        "roles": [role] if role else [],
        "is_verified": True,
        "publication": "Pub",
        "avatar_url": None,
        "bio": "Bio",
    }


def _review_row(review_id, user_id, event_id, **kw):
    now = datetime.now(timezone.utc)
    d = {
        "id": review_id,
        "event_id": event_id,
        "user_id": user_id,
        "rating": 8,
        "headline": "Great",
        "content": "This is a sufficiently long review content.",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "scheduled_for": None,
        "published_at": now,
        "updated_at": now,
        "version": 1,
        "is_scheduled": False,
        "author_name": "User",
        "author_email": "u@example.com",
        "author_verified": True,
        "author_publication": "Pub",
        "author_avatar": None,
        "author_bio": "Bio",
        "is_verified_attendee": True,
        "watched_at": now,
        "watched_venue": "V",
        "watched_city": "C",
        "author_roles": ["customer"],
        "upvotes_count": 2,
        "versions_count": 1,
        "is_verified_pending": False,
        "views_count": 0,
        "shares_count": 0,
    }
    d.update(kw)
    return d


@pytest.mark.asyncio
async def test_reviews_helpers_and_optional_auth(monkeypatch):
    import routers.reviews as r

    assert r.is_approved_critic(None) is False
    assert r.is_approved_critic({"roles": ["critic"]}) is True
    assert r.is_approved_critic({"roles": ["admin"]}) is True
    assert r.is_approved_critic({"roles": []}) is False
    assert r.count_words("one two", {"a": "three four", "b": 1}) == 4
    naive = datetime.now() + timedelta(minutes=2)
    assert r.validate_schedule(naive).tzinfo is not None
    with pytest.raises(Exception):
        r.validate_schedule(datetime.now(timezone.utc))
    with pytest.raises(Exception):
        r.validate_schedule(datetime.now(timezone.utc) + timedelta(days=366))

    assert await r.get_optional_user(None, FakeConn()) is None
    assert await r.get_optional_user(MagicMock(credentials=""), FakeConn()) is None
    with patch.object(r, "verify_firebase_token", side_effect=Exception("bad")):
        assert await r.get_optional_user(MagicMock(credentials="x"), FakeConn()) is None
    with (
        patch.object(r, "verify_firebase_token", return_value={"uid": "u"}),
        patch.object(r, "is_email_verified", return_value=False),
    ):
        assert await r.get_optional_user(MagicMock(credentials="x"), FakeConn()) is None
    with (
        patch.object(r, "verify_firebase_token", return_value={"uid": "u"}),
        patch.object(r, "is_email_verified", return_value=True),
    ):
        conn = FakeConn(fetchrow_values=[None])
        assert await r.get_optional_user(MagicMock(credentials="x"), conn) is None
        conn = FakeConn(fetchrow_values=[{"status": "blocked", "roles": None}])
        assert await r.get_optional_user(MagicMock(credentials="x"), conn) is None
        conn = FakeConn(fetchrow_values=[{"status": "active", "roles": None, "id": uuid.uuid4()}])
        user = await r.get_optional_user(MagicMock(credentials="x"), conn)
        assert user["roles"] == []


@pytest.mark.asyncio
async def test_get_event_reviews_all_filters_and_empty():
    import routers.reviews as r

    eid, rid, uid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    row = _review_row(rid, uid, eid, author_roles=["critic"], sections_json="bad-json")
    comment = {
        "id": uuid.uuid4(),
        "review_id": rid,
        "user_id": uid,
        "parent_comment_id": None,
        "content": "Nice",
        "is_pinned": False,
        "created_at": datetime.now(timezone.utc),
        "author_name": "C",
        "author_avatar": None,
        "is_verified": True,
        "roles": ["critic"],
    }
    conn = FakeConn(
        fetchrow_values=[{"id": eid, "title": "Event"}],
        fetch_values=[
            [{"rating": 8, "roles": ["critic"], "is_verified": True}, {"rating": 5, "roles": [], "is_verified": False}],
            [row],
            [{"review_id": rid}],
            [{"review_id": rid}],
            [comment],
        ],
    )
    result = await r.get_event_reviews(
        eid, critic_only=True, audience_only=None, sort_by="highest", current_user={"id": uid}, conn=conn
    )
    assert result.event_id == str(eid) and result.aggregates.total_critic_reviews == 1
    assert result.reviews[0].has_upvoted is True and result.reviews[0].has_reported is True

    # audience and lowest/helpful branches, with no reviews and no current user.
    conn = FakeConn(
        fetchrow_values=[{"id": eid, "title": "Event"}],
        fetch_values=[[{"rating": 4, "roles": [], "is_verified": False}], [], [], []],
    )
    result = await r.get_event_reviews(eid, audience_only=True, sort_by="lowest", current_user=None, conn=conn)
    assert result.reviews == []
    conn = FakeConn(fetchrow_values=[{"id": eid, "title": "Event"}], fetch_values=[[], [], [], []])
    await r.get_event_reviews(eid, sort_by="helpful", current_user=None, conn=conn)

    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.get_event_reviews(eid, conn=conn)


@pytest.mark.asyncio
async def test_get_my_review_and_ai_summary(monkeypatch):
    import routers.reviews as r

    eid, uid = uuid.uuid4(), uuid.uuid4()
    conn = FakeConn(fetchrow_values=[None])
    assert await r.get_my_review(eid, {"id": uid}, conn) == {"review": None}
    when = datetime.now(timezone.utc)
    conn = FakeConn(
        fetchrow_values=[
            {
                "id": uuid.uuid4(),
                "rating": 8,
                "rating_scale": "out_of_10",
                "display_rating": 8,
                "headline": "H",
                "content": "C",
                "sections_json": None,
                "media_url": None,
                "is_spoiler": False,
                "is_draft": False,
                "version": 2,
                "scheduled_for": when,
                "is_scheduled": True,
            }
        ]
    )
    result = await r.get_my_review(eid, {"id": uid}, conn)
    assert result["review"]["scheduled_for"] == when.isoformat()

    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.get_ai_review_summary(eid, conn)

    now = datetime.now(timezone.utc)
    cache = {
        "generated_at": now,
        "review_count": 1,
        "source_review_updated_at": now,
        "audience_rating": 7,
        "critic_rating": 8,
        "overall_rating": 7.5,
        "audience_summary": "A",
        "critic_summary": "C",
        "overall_summary": "O",
        "audience_liked": None,
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }
    conn = FakeConn(
        fetchrow_values=[{"id": eid, "title": "E"}, {"review_count": 1, "source_review_updated_at": now}, cache]
    )
    result = await r.get_ai_review_summary(eid, conn)
    assert result["cached"] is True

    reviews = [
        {"rating": 8, "review_type": "critic", "headline": "H", "content": "C", "is_spoiler": False},
        {"rating": 6, "review_type": "audience", "headline": "H", "content": "C", "is_spoiler": False},
    ]
    ai = {
        "audience_summary": "A",
        "critic_summary": "C",
        "overall_summary": "O",
        "audience_liked": ["x"],
        "audience_disliked": [],
        "critic_liked": ["y"],
        "critic_disliked": [],
    }
    conn = FakeConn(
        fetchrow_values=[{"id": eid, "title": "E"}, {"review_count": 2, "source_review_updated_at": now}, None],
        fetch_values=[reviews],
    )
    with patch.object(r, "generate_summary", AsyncMock(return_value=ai)):
        result = await r.get_ai_review_summary(eid, conn)
    assert result["cached"] is False and result["overall_rating"] == 7.0
    with patch.object(r, "generate_summary", AsyncMock(side_effect=RuntimeError("down"))):
        conn = FakeConn(
            fetchrow_values=[{"id": eid, "title": "E"}, {"review_count": 0, "source_review_updated_at": None}, None],
            fetch_values=[[]],
        )
        with pytest.raises(Exception):
            await r.get_ai_review_summary(eid, conn)
    with patch.object(r, "generate_summary", AsyncMock(side_effect=Exception("bad"))):
        conn = FakeConn(
            fetchrow_values=[{"id": eid, "title": "E"}, {"review_count": 0, "source_review_updated_at": None}, None],
            fetch_values=[[]],
        )
        with pytest.raises(Exception):
            await r.get_ai_review_summary(eid, conn)


@pytest.mark.asyncio
async def test_submit_review_paths(monkeypatch):
    import routers.reviews as r
    from schemas.reviews import CreateReviewRequest

    eid, uid, rid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    user = _review_user(uid=uid)
    base = dict(event_id=eid, rating=8, headline="Great movie", content="This is a sufficiently long audience review.")

    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base), user, conn)
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base, sections={"Story": "x"}), user, conn)
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base, media_url="x"), user, conn)
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(
            CreateReviewRequest(**base, scheduled_for=datetime.now(timezone.utc) + timedelta(minutes=2)), user, conn
        )

    critic = _review_user("critic", uid)
    short = dict(event_id=eid, rating=8, headline="Great movie", content="short")
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**short), critic, conn)
    long_content = "word " * (r.CRITIC_MAX_WORDS + 1)
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base, content=long_content), critic, conn)
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base, media_url="bad"), critic, conn)
    conn = FakeConn(fetchrow_values=[{"id": eid}, None])
    with pytest.raises(Exception):
        await r.submit_review(
            CreateReviewRequest(**base, is_draft=True, scheduled_for=datetime.now(timezone.utc) + timedelta(minutes=2)),
            critic,
            conn,
        )

    conn = FakeConn(fetchrow_values=[{"id": eid}, {"id": rid, "version": 1}])
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base), user, conn)

    # success customer
    row = {
        "id": rid,
        "event_id": eid,
        "rating": 8,
        "headline": "Great movie",
        "content": base["content"],
        "media_url": None,
        "is_spoiler": False,
        "is_draft": False,
        "scheduled_for": None,
        "version": 1,
        "published_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    conn = FakeConn(fetchrow_values=[{"id": eid}, None, row])
    result = await r.submit_review(CreateReviewRequest(**base), user, conn)
    assert result.id == str(rid)

    # unique violation
    conn = FakeConn(fetchrow_values=[{"id": eid}, None], execute_values=[None])
    conn.execute.side_effect = __import__("asyncpg").UniqueViolationError("dup")
    with pytest.raises(Exception):
        await r.submit_review(CreateReviewRequest(**base), user, conn)

    # critic scheduled success
    future = datetime.now(timezone.utc) + timedelta(minutes=2)
    critic_body = CreateReviewRequest(
        **{**base, "content": "This is a sufficiently long critic review with enough words for validation."},
        sections={"Story": "Excellent story"},
        media_url="https://x",
        scheduled_for=future,
    )
    conn = FakeConn(
        fetchrow_values=[{"id": eid}, None, dict(row, id=rid, scheduled_for=future, is_draft=False)],
        execute_values=[None],
    )
    result = await r.submit_review(critic_body, critic, conn)
    assert result.author.role == "critic"


@pytest.mark.asyncio
async def test_update_review_paths():
    import routers.reviews as r
    from schemas.reviews import UpdateReviewRequest

    rid, uid, eid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    user = _review_user(uid=uid)
    base_review = {
        "id": rid,
        "event_id": eid,
        "user_id": uid,
        "rating": 7,
        "headline": "Old",
        "content": "Old content that is long enough.",
        "sections_json": '{"Story":"old"}',
        "media_url": None,
        "is_spoiler": False,
        "is_draft": True,
        "scheduled_for": None,
        "published_at": now,
        "updated_at": now,
        "version": 1,
        "is_scheduled": False,
    }
    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.update_review(rid, UpdateReviewRequest(), user, conn)
    conn = FakeConn(fetchrow_values=[dict(base_review, user_id=uuid.uuid4())])
    with pytest.raises(Exception):
        await r.update_review(rid, UpdateReviewRequest(), user, conn)
    for kwargs in ({"sections": {"Story": "x"}}, {"media_url": "x"}, {"scheduled_for": now + timedelta(minutes=2)}):
        conn = FakeConn(fetchrow_values=[base_review])
        with pytest.raises(Exception):
            await r.update_review(rid, UpdateReviewRequest(**kwargs), user, conn)

    # critic validation branches
    critic = _review_user("critic", uid)
    conn = FakeConn(fetchrow_values=[base_review])
    with pytest.raises(Exception):
        await r.update_review(rid, UpdateReviewRequest(content="tiny"), critic, conn)
    conn = FakeConn(fetchrow_values=[base_review])
    with pytest.raises(Exception):
        await r.update_review(rid, UpdateReviewRequest(content="word " * (r.CRITIC_MAX_WORDS + 1)), critic, conn)
    conn = FakeConn(fetchrow_values=[base_review])
    with pytest.raises(Exception):
        await r.update_review(
            rid, UpdateReviewRequest(content="long enough content here", media_url="bad"), critic, conn
        )

    # draft cannot schedule
    conn = FakeConn(fetchrow_values=[base_review])
    with pytest.raises(Exception):
        await r.update_review(
            rid, UpdateReviewRequest(is_draft=True, scheduled_for=now + timedelta(minutes=2)), user, conn
        )

    # publish draft with content change
    updated = dict(base_review, is_draft=False, version=2, scheduled_for=None)
    conn = FakeConn(fetchrow_values=[base_review, updated])
    result = await r.update_review(
        rid, UpdateReviewRequest(content="A changed and sufficiently long review body.", publish_now=True), user, conn
    )
    assert result.version == 2

    # published review cannot publish/draft/schedule
    public = dict(base_review, is_draft=False, is_scheduled=False)
    for kwargs in ({"publish_now": True}, {"is_draft": True}, {"scheduled_for": now + timedelta(minutes=2)}):
        conn = FakeConn(fetchrow_values=[public])
        with pytest.raises(Exception):
            await r.update_review(rid, UpdateReviewRequest(**kwargs), user, conn)

    # scheduled review can be rescheduled
    scheduled = dict(base_review, is_draft=False, is_scheduled=True, scheduled_for=now + timedelta(hours=1))
    new_time = now + timedelta(hours=2)
    conn = FakeConn(fetchrow_values=[scheduled, dict(scheduled, scheduled_for=new_time, published_at=new_time)])
    result = await r.update_review(
        rid,
        UpdateReviewRequest(
            content="This is a sufficiently long updated critic review with enough words.", scheduled_for=new_time
        ),
        critic,
        conn,
    )
    assert result.scheduled_for == new_time

    # no content change
    public2 = dict(base_review, is_draft=False, is_scheduled=False)
    conn = FakeConn(fetchrow_values=[public2, public2])
    result = await r.update_review(rid, UpdateReviewRequest(), user, conn)
    assert result.version == 1


@pytest.mark.asyncio
async def test_delete_upvote_versions_revert_comments_pin_export_reports_profile():
    import routers.reviews as r
    from schemas.reviews import CommentCreate

    rid, uid, eid, cid, vid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    user = _review_user(uid=uid)

    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.delete_review(rid, user, conn)
    conn = FakeConn(fetchrow_values=[{"id": rid, "user_id": uuid.uuid4()}], fetchval_values=[False])
    with pytest.raises(Exception):
        await r.delete_review(rid, {**user, "roles": ["manager"]}, conn)
    review = {
        "id": rid,
        "event_id": eid,
        "user_id": uid,
        "rating": 8,
        "headline": "H",
        "content": "C",
        "sections_json": None,
        "media_url": None,
        "is_spoiler": False,
        "version": 1,
        "published_at": now,
        "updated_at": now,
    }
    versions = [
        {
            "version_number": 1,
            "rating": 8,
            "headline": "H",
            "content": "C",
            "sections_json": None,
            "is_spoiler": False,
            "change_summary": "x",
            "created_at": now,
        }
    ]
    comments = [
        {
            "id": cid,
            "parent_comment_id": None,
            "user_id": uuid.uuid4(),
            "content": "c",
            "is_pinned": False,
            "created_at": now,
        }
    ]
    conn = FakeConn(fetchrow_values=[review], fetch_values=[versions, comments], fetchval_values=[2])
    result = await r.delete_review(rid, user, conn)
    assert result == {"deleted": True}

    conn = FakeConn(fetchval_values=[False])
    with pytest.raises(Exception):
        await r.toggle_upvote(rid, user, conn)
    conn = FakeConn(fetchval_values=[True, 3], fetchrow_values=[None])
    result = await r.toggle_upvote(rid, user, conn)
    assert result["upvoted"] is True
    conn = FakeConn(fetchval_values=[True, 2], fetchrow_values=[{"id": uuid.uuid4()}])
    result = await r.toggle_upvote(rid, user, conn)
    assert result["upvoted"] is False

    # versions: private denied, owner allowed, admin allowed
    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.list_review_versions(rid, None, conn)
    conn = FakeConn(fetchrow_values=[{"user_id": uuid.uuid4(), "is_public": False}])
    with pytest.raises(Exception):
        await r.list_review_versions(rid, user, conn)
    vrow = {
        "id": vid,
        "review_id": rid,
        "version_number": 1,
        "rating": 8,
        "headline": "H",
        "content": "C",
        "sections_json": '{"Story":"x"}',
        "is_spoiler": False,
        "change_summary": "x",
        "created_at": now,
    }
    conn = FakeConn(fetchrow_values=[{"user_id": uid, "is_public": False}], fetch_values=[[vrow]])
    result = await r.list_review_versions(rid, user, conn)
    assert result[0].sections_json == {"Story": "x"}
    conn = FakeConn(fetchrow_values=[{"user_id": uuid.uuid4(), "is_public": True}], fetch_values=[[vrow]])
    result = await r.list_review_versions(rid, None, conn)
    assert result[0].id == str(vid)

    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.revert_review_version(rid, vid, user, conn)
    conn = FakeConn(fetchrow_values=[review])
    with pytest.raises(Exception):
        await r.revert_review_version(rid, vid, user, conn)
    conn = FakeConn(fetchrow_values=[review, None])
    with pytest.raises(Exception):
        await r.revert_review_version(rid, vid, user, conn)
    conn = FakeConn(fetchrow_values=[review, vrow])
    result = await r.revert_review_version(rid, vid, user, conn)
    assert "Successfully reverted" in result["message"]

    # comments
    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.post_comment(rid, CommentCreate(content="Hi"), user, conn)
    conn = FakeConn(fetchrow_values=[{"id": rid, "user_id": uuid.uuid4(), "is_public": True}, None])
    with pytest.raises(Exception):
        await r.post_comment(rid, CommentCreate(content="Hi", parent_comment_id=cid), user, conn)
    conn = FakeConn(
        fetchrow_values=[
            {"id": rid, "user_id": uid, "is_public": True},
            {"id": cid, "review_id": rid, "parent_comment_id": uuid.uuid4()},
            {
                "id": uuid.uuid4(),
                "review_id": rid,
                "user_id": uid,
                "content": "Hi",
                "is_pinned": False,
                "created_at": now,
            },
        ]
    )
    result = await r.post_comment(rid, CommentCreate(content="Hi", parent_comment_id=cid), user, conn)
    assert result.parent_comment_id is not None
    conn = FakeConn(
        fetchrow_values=[
            {"id": rid, "user_id": uid, "is_public": True},
            {
                "id": uuid.uuid4(),
                "review_id": rid,
                "user_id": uid,
                "content": "Hi",
                "is_pinned": False,
                "created_at": now,
            },
        ]
    )
    result = await r.post_comment(rid, CommentCreate(content="Hi"), {**user, "roles": ["critic"]}, conn)
    assert result.is_critic is True

    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.toggle_pin_comment(cid, user, conn)
    conn = FakeConn(fetchrow_values=[{"review_author_id": uuid.uuid4(), "parent_comment_id": None, "is_pinned": False}])
    with pytest.raises(Exception):
        await r.toggle_pin_comment(cid, user, conn)
    conn = FakeConn(fetchrow_values=[{"review_author_id": uid, "parent_comment_id": cid, "is_pinned": False}])
    with pytest.raises(Exception):
        await r.toggle_pin_comment(cid, user, conn)
    conn = FakeConn(fetchrow_values=[{"review_author_id": uid, "parent_comment_id": None, "is_pinned": False}])
    result = await r.toggle_pin_comment(cid, user, conn)
    assert result["is_pinned"] is True

    # export
    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.export_review(rid, "txt", conn)
    row = {
        "event_title": "Movie",
        "author_name": "Critic",
        "publication": None,
        "published_at": now,
        "rating": 7,
        "headline": "Good",
        "content": "Text",
    }
    conn = FakeConn(fetchrow_values=[row])
    resp = await r.export_review(rid, "txt", conn)
    assert resp.media_type == "text/plain"
    conn = FakeConn(fetchrow_values=[dict(row, publication="Pub", rating=5)])
    resp = await r.export_review(rid, "markdown", conn)
    assert resp.media_type == "text/markdown"

    # report / moderator / resolve
    assert r.require_moderator({"roles": ["manager"]})["roles"] == ["manager"]
    assert r.require_moderator({"roles": ["admin"]})["roles"] == ["admin"]
    with pytest.raises(Exception):
        r.require_moderator({"roles": []})
    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.report_review(rid, r.ReportCreate(reason="spam"), user, conn)
    conn = FakeConn(fetchrow_values=[{"user_id": uid, "is_public": True}])
    with pytest.raises(Exception):
        await r.report_review(rid, r.ReportCreate(reason="spam"), user, conn)
    conn = FakeConn(fetchrow_values=[{"user_id": uuid.uuid4(), "is_public": True}])
    result = await r.report_review(rid, r.ReportCreate(reason="spam", details="  details  "), user, conn)
    assert result["reported"]
    conn = FakeConn(fetchrow_values=[{"user_id": uuid.uuid4(), "is_public": True}])
    import asyncpg

    conn.execute.side_effect = asyncpg.UniqueViolationError("dup")
    with pytest.raises(Exception):
        await r.report_review(rid, r.ReportCreate(reason="spam"), user, conn)

    report_row = {
        "id": uuid.uuid4(),
        "review_id": rid,
        "reason": "spam",
        "details": "d",
        "status": "open",
        "created_at": now,
        "reporter_name": "R",
        "rating": 8,
        "headline": "H",
        "content": "C",
        "is_spoiler": False,
        "event_id": eid,
        "event_title": "E",
        "author_name": "A",
        "is_public": True,
    }
    conn = FakeConn(fetch_values=[[report_row, dict(report_row, id=uuid.uuid4(), status="reviewed")]])
    result = await r.list_review_reports("all", user, conn)
    assert len(result["items"]) == 1 and result["items"][0]["open_count"] == 1
    conn = FakeConn(execute_values=["UPDATE 2"])
    result = await r.resolve_review_reports(rid, r.ReportResolve(status="dismissed"), user, conn)
    assert result["updated"] == 2
    conn = FakeConn(execute_values=["UPDATE 0"])
    with pytest.raises(Exception):
        await r.resolve_review_reports(rid, r.ReportResolve(status="reviewed"), user, conn)

    # critic profile
    conn = FakeConn(fetchrow_values=[None])
    with pytest.raises(Exception):
        await r.get_critic_profile(uid, conn)
    conn = FakeConn(
        fetchrow_values=[
            {"id": uid, "name": "U", "email": "e", "publication": "P", "avatar_url": None, "bio": "B", "roles": []}
        ]
    )
    with pytest.raises(Exception):
        await r.get_critic_profile(uid, conn)
    rr = {
        "id": rid,
        "event_id": eid,
        "rating": 8,
        "headline": "H",
        "content": "C",
        "sections_json": "bad",
        "media_url": None,
        "is_spoiler": False,
        "version": 1,
        "published_at": now,
        "updated_at": now,
        "event_title": "E",
        "event_poster": None,
        "event_genre": "G",
        "upvotes_count": 2,
    }
    conn = FakeConn(
        fetchrow_values=[
            {
                "id": uid,
                "name": "U",
                "email": "e",
                "publication": "P",
                "avatar_url": None,
                "bio": "B",
                "roles": ["critic"],
            }
        ],
        fetch_values=[[rr]],
    )
    result = await r.get_critic_profile(uid, conn)
    assert result.total_reviews == 1 and result.rating_history["8"] == 1
