import runpy
import sys
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from services import verification_security as vs
from services import trust_tier_service as tts
from services import refund_status as rs
from services import supabase_storage as ss
from services import transfer_reimbursement as tr
from services import admin_users as au
from services import avatar_storage as av
from services import email_service as es
from services import event_images as ei
from services import duplicate_detection as dd
from services import identity_validators as iv
from services import manager_analytics as ma
from services import reconciliation as rec
from services import settlements as st
from services import session_service as sess


# ---------------------------------------------------------------------------
# verification_security.py
# ---------------------------------------------------------------------------


def test_verification_security_import_without_dotenv(monkeypatch):
    # Exercise the optional-dependency fallback without disturbing the
    # already-imported module for the rest of the batch.
    import builtins

    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "dotenv":
            raise ImportError("dotenv intentionally unavailable")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    ns = runpy.run_module("services.verification_security", run_name="verification_security_no_dotenv")
    assert ns["DEFAULT_PEPPER"]


@pytest.mark.parametrize(
    "value, expected",
    [
        ("AB1234", "AB**34"),
        ("ABC", "****"),
        ("", None),
        (None, None),
    ],
)
def test_mask_pan_nonstandard_lengths(value, expected):
    assert vs.mask_pan(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        ("ABC1234", "ABC*234"),
        ("123456", "******"),
    ],
)
def test_mask_gstin_nonstandard_lengths(value, expected):
    assert vs.mask_gstin(value) == expected


# ---------------------------------------------------------------------------
# trust_tier_service.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trust_tier_rules_invalid_json_falls_back_to_empty_rules():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "tier": "TIER_X",
            "max_live_shows": 4,
            "payout_hold_days": 7,
            "rules": "{not-json",
            "description": "x",
        }
    )
    out = await tts.get_trust_tier_rules(conn, "TIER_X")
    assert out["rules"] == {}


# ---------------------------------------------------------------------------
# refund_status.py
# ---------------------------------------------------------------------------


def test_refund_from_gateway_defaults_and_normalizes():
    assert rs.from_gateway(None) == rs.PENDING
    assert rs.from_gateway("processed") == rs.REFUNDED


# ---------------------------------------------------------------------------
# supabase_storage.py
# ---------------------------------------------------------------------------


class _FakeHTTPResponse:
    def __init__(self, status_code=200, text="", payload=None):
        self.status_code = status_code
        self.text = text
        self._payload = payload

    def json(self):
        return self._payload


class _FakeAsyncClient:
    def __init__(self, get_resp=None, post_resp=None):
        self.get_resp = get_resp
        self.post_resp = post_resp
        self.posts = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, *args, **kwargs):
        return self.get_resp

    async def post(self, *args, **kwargs):
        self.posts.append((args, kwargs))
        return self.post_resp


@pytest.mark.asyncio
async def test_supabase_bucket_creation_failure(monkeypatch):
    monkeypatch.setattr(ss, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(ss, "SUPABASE_SERVICE_KEY", "service-key")
    client = _FakeAsyncClient(
        get_resp=_FakeHTTPResponse(404, "not found"),
        post_resp=_FakeHTTPResponse(500, "create failed"),
    )
    monkeypatch.setattr(ss.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(ss.StorageError, match="Failed to create bucket"):
        await ss.ensure_bucket_exists("docs")


@pytest.mark.asyncio
async def test_supabase_signed_url_absolute_and_relative(monkeypatch):
    monkeypatch.setattr(ss, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(ss, "SUPABASE_SERVICE_KEY", "service-key")

    client = _FakeAsyncClient(
        post_resp=_FakeHTTPResponse(200, payload={"signedURL": "https://cdn.example/signed"}),
    )
    monkeypatch.setattr(ss.httpx, "AsyncClient", lambda **kwargs: client)
    out = await ss.create_signed_url("a/b.pdf", expires_in=30)
    assert out["signed_url"] == "https://cdn.example/signed"
    assert out["expires_in"] == 30

    client = _FakeAsyncClient(
        post_resp=_FakeHTTPResponse(200, payload={"url": "/object/sign/docs/a.pdf"}),
    )
    monkeypatch.setattr(ss.httpx, "AsyncClient", lambda **kwargs: client)
    out = await ss.create_signed_url("a.pdf", bucket_name="docs")
    assert out["signed_url"] == "https://example.supabase.co/storage/v1/object/sign/docs/a.pdf"


# ---------------------------------------------------------------------------
# transfer_reimbursement.py
# ---------------------------------------------------------------------------


def test_transfer_reimbursement_main_success(monkeypatch, capsys):
    reference = "11111111-1111-1111-1111-111111111111"

    class FakeParser:
        def __init__(self, *args, **kwargs):
            pass

        def add_argument(self, *args, **kwargs):
            return None

        def parse_args(self):
            return SimpleNamespace(
                reference=__import__("uuid").UUID(reference),
                amount_paise=100,
                payout_id=None,
            )

        def exit(self, code=0, message=None):
            raise AssertionError(f"unexpected parser.exit: {code} {message}")

    monkeypatch.setattr("argparse.ArgumentParser", FakeParser)
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_key123")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "1234567890")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_123")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "fund_account_id": "fa_123",
                "amount": 100,
                "currency": "INR",
                "reference_id": reference,
                "id": "pout_123",
                "status": "processed",
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(tr.httpx, "Client", FakeClient)
    old_argv = sys.argv
    sys.argv = ["transfer_reimbursement.py"]
    try:
        runpy.run_module("services.transfer_reimbursement", run_name="__main__")
    finally:
        sys.argv = old_argv
    assert "pout_123" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# admin_users.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_change_role_rejects_invalid_role():
    conn = MagicMock()
    with pytest.raises(HTTPException) as exc:
        await au.change_role(conn, {"id": "admin"}, "user", "customer", "add", "reason")
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_admin_change_status_rejects_invalid_status():
    conn = MagicMock()
    with pytest.raises(HTTPException) as exc:
        await au.change_status(conn, {"id": "admin"}, "user", "pending", "reason")
    assert exc.value.status_code == 400


# ---------------------------------------------------------------------------
# avatar_storage.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_avatar_ensure_bucket_existing_returns(monkeypatch):
    monkeypatch.setattr(av, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(av, "SUPABASE_SERVICE_KEY", "key")
    client = _FakeAsyncClient(get_resp=_FakeHTTPResponse(200), post_resp=_FakeHTTPResponse(500))
    monkeypatch.setattr(av.httpx, "AsyncClient", lambda **kwargs: client)
    assert await av._ensure_public_bucket(client) is None


@pytest.mark.asyncio
async def test_avatar_ensure_bucket_failure_and_upload_failure(monkeypatch):
    monkeypatch.setattr(av, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(av, "SUPABASE_SERVICE_KEY", "key")

    client = _FakeAsyncClient(
        get_resp=_FakeHTTPResponse(404),
        post_resp=_FakeHTTPResponse(500, "nope"),
    )
    monkeypatch.setattr(av.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(av.AvatarError, match="Could not prepare"):
        await av._ensure_public_bucket(client)

    client = _FakeAsyncClient(
        get_resp=_FakeHTTPResponse(200),
        post_resp=_FakeHTTPResponse(500, "upload failed"),
    )
    monkeypatch.setattr(av.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(av.AvatarError, match="Could not save"):
        await av.upload_avatar("user-1", b"jpeg")


@pytest.mark.asyncio
async def test_avatar_delete_ignores_http_error(monkeypatch):
    monkeypatch.setattr(av, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(av, "SUPABASE_SERVICE_KEY", "key")

    class FailingClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def request(self, *args, **kwargs):
            raise av.httpx.HTTPError("network")

    monkeypatch.setattr(av.httpx, "AsyncClient", lambda **kwargs: FailingClient())
    await av.delete_avatar("https://example.supabase.co/storage/v1/object/public/avatars/u/x.jpg")
    await av.delete_avatar("https://other.example/photo.jpg")


# ---------------------------------------------------------------------------
# email_service.py
# ---------------------------------------------------------------------------


def test_email_service_pdf_failure_is_nonfatal(monkeypatch):
    monkeypatch.setattr(es, "GMAIL_USER", "sender@example.com")
    monkeypatch.setattr(es, "GMAIL_APP_PASSWORD", "secret")
    monkeypatch.setattr(es, "build_ticket_pdf", lambda data: (_ for _ in ()).throw(RuntimeError("pdf boom")))

    smtp = MagicMock()

    class SMTPFactory:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return smtp

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(es.smtplib, "SMTP_SSL", SMTPFactory)
    es._send_email_sync(
        {
            "user_email": "u@example.com",
            "user_name": "User",
            "event_title": "Event",
            "start_time": "",
            "booking_id": "12345678",
        }
    )
    smtp.login.assert_called_once_with("sender@example.com", "secret")
    smtp.sendmail.assert_called_once()


# ---------------------------------------------------------------------------
# event_images.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_event_image_ensure_bucket_existing_returns(monkeypatch):
    monkeypatch.setattr(ei, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(ei, "SUPABASE_SERVICE_KEY", "key")
    client = _FakeAsyncClient(get_resp=_FakeHTTPResponse(200), post_resp=_FakeHTTPResponse(500))
    monkeypatch.setattr(ei.httpx, "AsyncClient", lambda **kwargs: client)
    assert await ei._ensure_public_bucket(client) is None


@pytest.mark.asyncio
async def test_event_image_bucket_and_upload_failures(monkeypatch):
    monkeypatch.setattr(ei, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(ei, "SUPABASE_SERVICE_KEY", "key")

    client = _FakeAsyncClient(
        get_resp=_FakeHTTPResponse(404),
        post_resp=_FakeHTTPResponse(500, "bad"),
    )
    monkeypatch.setattr(ei.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(ei.EventImageError, match="Could not prepare"):
        await ei._ensure_public_bucket(client)

    client = _FakeAsyncClient(
        get_resp=_FakeHTTPResponse(200),
        post_resp=_FakeHTTPResponse(500, "bad"),
    )
    monkeypatch.setattr(ei.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(ei.EventImageError, match="Could not save"):
        await ei.upload_event_image("user", "poster", b"jpeg")


# ---------------------------------------------------------------------------
# duplicate_detection.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_duplicate_detection_gstin_and_bank_paths():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {
                "kind": "gstin",
                "case_id": "22222222-2222-2222-2222-222222222222",
                "case_type": "organizer",
                "created_at": None,
            },
            {
                "kind": "bank_account",
                "case_id": "33333333-3333-3333-3333-333333333333",
                "case_type": "organizer",
                "created_at": None,
            },
        ]
    )
    out = await dd.check_duplicate_collisions(
        conn,
        __import__("uuid").UUID("11111111-1111-1111-1111-111111111111"),
        gstin="24ABCDE1234F1Z5",
        bank_account="1234567890",
    )
    assert [x["kind"] for x in out] == ["gstin", "bank_account"]
    assert out[0]["created_at"] is None


@pytest.mark.asyncio
async def test_duplicate_detection_updates_existing_fingerprint():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"id": "fp-pan"},
            None,
        ]
    )
    conn.execute = AsyncMock()
    case_id = __import__("uuid").UUID("11111111-1111-1111-1111-111111111111")
    count = await dd.register_case_fingerprints(conn, case_id, pan="ABCDE1234F", gstin="24ABCDE1234F1Z5")
    assert count == 2
    assert conn.execute.await_count == 2


# ---------------------------------------------------------------------------
# identity_validators.py
# ---------------------------------------------------------------------------


def _valid_gstin_with_pan(pan="ABCDE1234F"):
    prefix = "24" + pan + "1Z"
    return prefix + iv.calculate_gstin_checksum(prefix)


def test_identity_gstin_invalid_embedded_pan(monkeypatch):
    prefix = _valid_gstin_with_pan()
    original_validate_pan = iv.validate_pan

    def fake_validate_pan(pan, business_type=None):
        if pan == prefix[2:12]:
            return iv.ValidationResult(is_valid=False, error_message="bad embedded PAN")
        return original_validate_pan(pan, business_type)

    monkeypatch.setattr(iv, "validate_pan", fake_validate_pan)
    out = iv.validate_gstin(prefix)
    assert not out.is_valid
    assert out.error_code == "INVALID_EMBEDDED_PAN"


def test_identity_gstin_checksum_computation_error(monkeypatch):
    gstin = _valid_gstin_with_pan()
    monkeypatch.setattr(iv, "calculate_gstin_checksum", lambda _: (_ for _ in ()).throw(RuntimeError("boom")))
    out = iv.validate_gstin(gstin)
    assert not out.is_valid
    assert out.error_code == "CHECKSUM_COMPUTATION_ERROR"


def test_identity_checksum_rejects_invalid_character():
    with pytest.raises(ValueError, match="Invalid character"):
        iv.calculate_gstin_checksum("24ABCDE1234F1?")


def test_identity_gstin_bad_checksum():
    gstin = _valid_gstin_with_pan()
    bad = gstin[:-1] + ("0" if gstin[-1] != "0" else "1")
    out = iv.validate_gstin(bad)
    assert not out.is_valid
    assert out.error_code == "INVALID_CHECKSUM"


# ---------------------------------------------------------------------------
# manager_analytics.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manager_analytics_alerts_more_hot_and_slow_shows(monkeypatch):
    now = datetime.now(timezone.utc)
    hot = []
    slow = []
    for i in range(4):
        hot.append(
            {
                "id": f"h{i}",
                "start_time": now + timedelta(hours=10 + i),
                "status": "scheduled",
                "dynamic_pricing": False,
                "base_price": 100,
                "event_id": "event-hot",
                "title": f"Hot {i}",
                "event_type": "movie",
                "venue": "V",
                "screen": "S",
                "capacity": 100,
                "sold": 90,
                "revenue": 9000,
                "tickets": 90,
            }
        )
    for i in range(4):
        slow.append(
            {
                "id": f"s{i}",
                "start_time": now + timedelta(hours=2 + i),
                "status": "scheduled",
                "dynamic_pricing": False,
                "base_price": 100,
                "event_id": "event-slow",
                "title": f"Slow {i}",
                "event_type": "movie",
                "venue": "V",
                "screen": "S",
                "capacity": 100,
                "sold": 10,
                "revenue": 1000,
                "tickets": 10,
            }
        )

    class Conn:
        async def fetch(self, query, *args):
            if "FROM shows s" in query and "show_seats" in query:
                return hot + slow
            return []

        async def fetchrow(self, query, *args):
            if "AVG(r.rating)" in query:
                return {"avg": None, "n": 0}
            if "COUNT(*) AS bookings" in query:
                return {"bookings": 0, "tickets": 0, "amount": 0, "buyers": 0}
            return {"gross": 0, "refunds": 0}

        async def fetchval(self, query, *args):
            return 0

    result = await ma.build_overview(Conn(), "owner", None, date.today(), date.today(), has_org=True)
    texts = [a["text"] for a in result["alerts"]]
    assert any("more upcoming show(s) are over 80% sold" in x for x in texts)
    assert any("more show(s) in the next 3 days are under 25% sold" in x for x in texts)


# ---------------------------------------------------------------------------
# reconciliation.py
# ---------------------------------------------------------------------------


def test_reconciliation_compare_more_settled_refunds():
    local = {
        "payment_id": "pay_1",
        "amount_paise": 1000,
        "currency": "INR",
        "order_id": "ord_1",
        "refunded_paise": 100,
        "booking_status": "confirmed",
    }
    gateway = {
        "payment_id": "pay_1",
        "amount_paise": 1000,
        "currency": "INR",
        "order_id": "ord_1",
        "refunded_paise": 100,
        "status": "captured",
    }
    settlement = {
        "status": "settled",
        "amount_paise": 1000,
        "refunds_settled_paise": 200,
    }
    diffs = rec.compare(local, gateway, settlement)
    assert any(d["field"] == "settled_refunds" for d in diffs)


def test_reconciliation_fetch_gateway_deduplicates_and_ignores_fetch_error():
    client = MagicMock()
    client.payment.all.side_effect = [
        {"items": [{"id": "pay_1", "status": "captured"}]},
    ]
    client.payment.fetch.side_effect = [
        {"id": "pay_2", "status": "captured"},
        Exception("missing"),
    ]
    lo = datetime(2026, 12, 1, tzinfo=timezone.utc)
    hi = datetime(2026, 12, 2, tzinfo=timezone.utc)
    out = rec.fetch_gateway_payments(client, lo, hi, ["pay_2", "pay_3"])
    ids = {x["id"] for x in out}
    assert ids == {"pay_1", "pay_2"}


# ---------------------------------------------------------------------------
# settlements.py
# ---------------------------------------------------------------------------


def test_settlements_ts_and_int_fallbacks():
    dt = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert st._ts(dt) is dt
    assert st._ts(None) is None
    assert st._int("not-a-number") == 0
    assert st._int(None) == 0


@pytest.mark.asyncio
async def test_settlements_import_rejects_bad_range():
    conn = MagicMock()
    with pytest.raises(ValueError, match="end date is before start date"):
        await st.import_settlements(conn, MagicMock(), date(2026, 2, 2), date(2026, 2, 1))


@pytest.mark.asyncio
async def test_settlements_import_fixture_path(monkeypatch):
    conn = MagicMock()
    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=tx)
    tx.__aexit__ = AsyncMock(return_value=False)
    conn.transaction.return_value = tx
    conn.fetchval = AsyncMock(side_effect=[True, False, True])

    monkeypatch.setattr(
        st,
        "load_fixture",
        lambda: (
            [{"id": "set_1", "amount": 1000, "fees": 100, "tax": 10}],
            [
                {"settlement_id": "set_1", "entity_id": "pay_1", "type": "payment", "amount": 900},
                {"settlement_id": "set_1", "entity_id": "pay_1", "type": "payment", "amount": 900},
                {"settlement_id": None, "entity_id": "pay_2"},
            ],
        ),
    )
    out = await st.import_settlements(
        conn, MagicMock(), date(2026, 1, 1), date(2026, 1, 1), actor_user_id="u1", use_fixture=True
    )
    assert out["source"] == "fixture"
    assert out["fetched_settlements"] == 1
    assert out["items_skipped"] == 2


# ---------------------------------------------------------------------------
# session_service.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_session_revoke_all_returns_zero_for_unexpected_db_response():
    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE weird")
    assert await sess.revoke_all_user_sessions(conn, "11111111-1111-1111-1111-111111111111") == 0


@pytest.mark.asyncio
async def test_session_revoke_all_returns_count():
    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 3")
    assert await sess.revoke_all_user_sessions(conn, "11111111-1111-1111-1111-111111111111") == 3
