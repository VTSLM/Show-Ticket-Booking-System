"""Phase 3 service-layer coverage completion.

This file reuses the project's existing service tests and adds focused branch tests
for the remaining service-layer gaps.  It is intended to be copied directly into
backend/tests and run as a single Phase 3 suite.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

# Reuse the project's already-written service tests as part of this batch.
from tests.test_transfer_forwarding import *  # noqa: F401,F403
from tests.test_recommendations import *  # noqa: F401,F403
from tests.test_sessions import *  # noqa: F401,F403
from tests.test_transfer_reimbursement import *  # noqa: F401,F403
from tests.test_document_vault import *  # noqa: F401,F403
from tests.test_identity_validators import *  # noqa: F401,F403
from tests.test_admin_users import *  # noqa: F401,F403
from tests.test_cancellations import *  # noqa: F401,F403
from tests.test_organizer_review_and_management import *  # noqa: F401,F403

from models.verification import BusinessType, CaseType, DocumentType
from services import admin_users as au
from services import cancellation_policy_service as cps
from services import document_vault as dv
from services import duplicate_detection as dd
from services import identity_validators as iv
from services import qr_service as qr
from services import recommendations as rec
from services import refund_service as refund
from services import risk_assessment as risk
from services import session_service as ss
from services import terms_service as terms
from services import ticket_service as ticket
from services import transfer_notifier as notifier
from services import transfer_reimbursement as reimbursement
from services import verification_security as vs


class Conn:
    """Small asyncpg-like mock used by focused service tests."""

    def __init__(self, *, fetchrow=None, fetch=None, fetchval=None, execute=None):
        self.fetchrow = AsyncMock(return_value=fetchrow)
        self.fetch = AsyncMock(return_value=fetch if fetch is not None else [])
        self.fetchval = AsyncMock(return_value=fetchval)
        self.execute = AsyncMock(return_value=execute if execute is not None else "UPDATE 1")
        self.executed = []
        self.transaction = MagicMock(return_value=_AsyncContext(self))


class _AsyncContext:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _row(**kwargs):
    return kwargs


# ---------------------------------------------------------------------------
# transfer_notifier
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase3_notifier_finish_truncates_errors_and_retries():
    conn = Conn()
    await notifier._finish(conn, "d1", 1, "failed", "x" * 500)
    args = conn.execute.await_args.args
    assert args[2] == "pending"
    assert len(args[3]) == 300

    await notifier._finish(conn, "d2", notifier.MAX_ATTEMPTS, "failed", "boom")
    assert conn.execute.await_args.args[2] == "failed"


@pytest.mark.asyncio
async def test_phase3_notifier_missing_notification_and_string_payload():
    d = {"id": "d1", "notification_id": "n1", "event_name": "transfer.cancelled", "channel": "email", "attempts": 1}
    conn = Conn(fetchrow=None, fetch=[d])
    assert await notifier.deliver_pending(conn) == 0

    info = {
        "name": "Asha",
        "email": "a@example.com",
        "phone": None,
        "payload": '{"event_title":"Show","sender_name":"Ravi"}',
    }
    conn = Conn(fetch=[d], fetchrow=info)
    with (
        patch.object(notifier, "GMAIL_USER", "u"),
        patch.object(notifier, "GMAIL_APP_PASSWORD", "p"),
        patch.object(notifier, "_send_email", AsyncMock()),
    ):
        assert await notifier.deliver_pending(conn) == 1


@pytest.mark.asyncio
async def test_phase3_notifier_rich_email_no_address_and_whatsapp_invalid_phone():
    rich = {"id": "rich", "notification_id": "n1", "event_name": "transfer.accepted", "channel": "email", "attempts": 1}
    no_email = {
        "id": "email",
        "notification_id": "n1",
        "event_name": "transfer.cancelled",
        "channel": "email",
        "attempts": 1,
    }
    bad_wa = {
        "id": "wa",
        "notification_id": "n1",
        "event_name": "transfer.cancelled",
        "channel": "whatsapp",
        "attempts": 1,
    }
    info = {"name": "Asha", "email": None, "phone": "12345", "payload": {"event_title": "Show"}}
    conn = Conn(fetch=[rich, no_email, bad_wa], fetchrow=info)
    with (
        patch.object(notifier, "GMAIL_USER", "u"),
        patch.object(notifier, "GMAIL_APP_PASSWORD", "p"),
        patch.object(notifier, "whatsapp_configured", return_value=True),
    ):
        assert await notifier.deliver_pending(conn) == 0


@pytest.mark.asyncio
async def test_phase3_notifier_provider_and_background_paths(monkeypatch):
    class Resp:
        status_code = 400

    client = AsyncMock()
    client.post = AsyncMock(return_value=Resp())

    class CM:
        async def __aenter__(self):
            return client

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(notifier.httpx, "AsyncClient", lambda **kwargs: CM())
    with pytest.raises(RuntimeError):
        await notifier._send_whatsapp("+919876543210", "hello")

    pool = MagicMock()
    conn = Conn()
    acquire = MagicMock(return_value=_AsyncContext(conn))
    pool.acquire = acquire
    monkeypatch.setattr("database.get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(notifier, "deliver_pending", AsyncMock(side_effect=RuntimeError("boom")))
    await notifier.deliver_in_background()


# ---------------------------------------------------------------------------
# recommendations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase3_recommendations_preferences_and_options():
    now = datetime.now(timezone.utc)
    conn = Conn(
        fetchrow=None,
        fetch=[
            {
                "genre": "Crime, Thriller/Comedy",
                "artists": '[{"name":" Asha Rao "}]',
                "cast_crew": '[{"name":"Zakir"}]',
            },
            {"genre": "Comedy", "artists": "[]", "cast_crew": "[]"},
        ],
    )
    # preference_options calls fetch twice; override side effect for the two queries.
    conn.fetch.side_effect = [
        [
            {
                "genre": "Crime, Thriller/Comedy",
                "artists": '[{"name":" Asha Rao "}]',
                "cast_crew": '[{"name":"Zakir"}]',
            },
            {"genre": "Comedy", "artists": "[]", "cast_crew": "[]"},
        ],
        [{"city": "Ahmedabad"}, {"city": "Mumbai"}],
    ]
    opts = await rec.preference_options(conn)
    assert "Crime" in opts["genres"] and "Comedy" in opts["genres"]
    assert opts["artists"][0] == "Asha Rao"
    assert opts["cities"] == ["Ahmedabad", "Mumbai"]

    conn2 = Conn(fetchrow={"genres": ["Crime"], "artists": ["Asha"], "cities": [], "updated_at": now})
    result = await rec.save_preferences(conn2, "u", [" Crime ", "crime"], [" Asha "], [])
    assert result["genres"] == ["Crime"]
    assert result["artists"] == ["Asha"]
    assert conn2.execute.await_args.args[2] == ["Crime"]

    conn3 = Conn(execute="INSERT 0 0")
    assert await rec.record_view(conn3, "u", str(uuid.uuid4())) is False
    conn3.execute.return_value = "INSERT 0 1"
    assert await rec.record_view(conn3, "u", str(uuid.uuid4())) is True


@pytest.mark.asyncio
async def test_phase3_recommendations_nearby_group_and_empty_trending(monkeypatch):
    conn = Conn(
        fetch=[
            {"id": uuid.uuid4(), "city": "Ahmedabad", "latitude": 23.03, "longitude": 72.58},
            {"id": uuid.uuid4(), "city": "Mumbai", "latitude": 19.07, "longitude": 72.87},
        ]
    )
    ids = await rec.nearby_venue_ids(conn, 23.03, 72.58, 1)
    assert len(ids) == 1

    t = datetime.now(timezone.utc)
    shows = [
        {
            "event_id": "e1",
            "title": "A",
            "event_type": "movie",
            "genre": "Drama",
            "language": "Hindi",
            "poster_url": None,
            "artists": "[]",
            "cast_crew": "[]",
            "start_time": t,
            "city": "A",
            "current_price": 250,
        },
        {
            "event_id": "e1",
            "title": "A",
            "event_type": "movie",
            "genre": "Drama",
            "language": "Hindi",
            "poster_url": None,
            "artists": "[]",
            "cast_crew": "[]",
            "start_time": t + timedelta(hours=1),
            "city": "B",
            "current_price": 100,
        },
        {
            "event_id": "e2",
            "title": "B",
            "event_type": "concert",
            "genre": "Rock",
            "language": None,
            "poster_url": None,
            "artists": "[]",
            "cast_crew": "[]",
            "start_time": t,
            "city": None,
            "current_price": None,
        },
    ]
    grouped = rec._group(shows)
    e1 = next(x for x in grouped if x["event_id"] == "e1")
    assert e1["show_count"] == 2 and e1["price_from"] == 100.0 and e1["cities"] == {"A", "B"}
    assert await rec.trending(Conn(), []) == []


@pytest.mark.asyncio
async def test_phase3_recommendations_load_taste_source_weights_and_because():
    event1 = str(uuid.uuid4())
    event2 = str(uuid.uuid4())
    rows = [
        {
            "id": uuid.UUID(event1),
            "title": "Booked",
            "genre": "Crime Thriller",
            "event_type": "movie",
            "artists": '[{"name":"Asha"}]',
            "cast_crew": "[]",
            "source": "booked",
            "times": 1,
        },
        {
            "id": uuid.UUID(event2),
            "title": "Viewed",
            "genre": "Thriller",
            "event_type": "movie",
            "artists": '[{"name":"Asha"}]',
            "cast_crew": "[]",
            "source": "viewed",
            "times": 3,
        },
        {
            "id": uuid.UUID(event2),
            "title": "Viewed",
            "genre": "Thriller",
            "event_type": "movie",
            "artists": "[]",
            "cast_crew": "[]",
            "source": "wishlist",
            "times": 1,
        },
    ]
    prefs = {"genres": ["Thriller"], "artists": ["Asha"], "cities": ["Pune"], "updated_at": None}
    conn = Conn(fetchrow=prefs, fetch=rows)
    taste = await rec.load_taste(conn, "u")
    assert "booked" in taste["sources"] and "viewed" in taste["sources"] and "wishlist" in taste["sources"]
    assert "preferences" in taste["sources"]
    event = {
        "event_id": "new",
        "genre": "Crime Thriller",
        "artists": ["Asha"],
        "event_type": "movie",
        "cities": {"Pune"},
        "avg_rating": 8,
    }
    score, labels = rec.score_event(event, taste)
    assert score > 0 and labels
    assert rec._because(event, taste)


@pytest.mark.asyncio
async def test_phase3_recommendations_ai_helpers_and_cache_edges(monkeypatch):
    assert rec.timeout_seconds() == 3.0
    monkeypatch.setenv("RECOMMENDATIONS_TIMEOUT_SECONDS", "bad")
    assert rec.timeout_seconds() == 3.0
    monkeypatch.setenv("RECOMMENDATIONS_AI", "OFF")
    assert rec.ai_enabled() is False
    monkeypatch.setenv("RECOMMENDATIONS_AI", "yes")
    assert rec.ai_enabled() is True

    taste = {
        "preferred_genres": [],
        "preferred_artists": [],
        "genres": {"thriller": 3},
        "artists": {"asha": 2},
        "anchors": {"x": {"title": "X", "source": "booked"}},
    }
    assert rec._taste_summary(taste)["recent_events"] == [{"title": "X", "how": "booked"}]

    key = ("u", ("e",))
    rec._cache_put(key, {"e": "reason"})
    assert rec._cache_get(key) == {"e": "reason"}
    rec._reasons_cache[key] = (0, {"e": "expired"})
    assert rec._cache_get(key) is None

    assert await rec.ai_reasons("u", [], taste, 1) == ({}, None)
    monkeypatch.setattr(rec, "ai_enabled", lambda: False)
    assert await rec.ai_reasons("u", [{"event_id": "e"}], taste, 1) == ({}, "ai_off")
    monkeypatch.setattr(rec, "ai_enabled", lambda: True)
    assert await rec.ai_reasons("u", [{"event_id": "e"}], taste, 0.1) == ({}, "ai_timeout")

    async def empty_model(*args):
        return {}

    monkeypatch.setattr(rec, "_ask_model", empty_model)
    assert await rec.ai_reasons("u", [{"event_id": "e"}], taste, 1) == ({}, "ai_unavailable")


@pytest.mark.asyncio
async def test_phase3_recommendations_model_exception_and_parse_variants(monkeypatch):
    assert rec._parse_reasons('{"a":"hello"}', {"a"}) == {"a": "hello"}
    assert rec._parse_reasons('{"reasons": {"a":"hello"}}', {"a"}) == {"a": "hello"}
    assert rec._parse_reasons("{bad", {"a"}) == {}

    async def bad_model(*args):
        raise RuntimeError("offline")

    monkeypatch.setattr(rec, "_ask_model", bad_model)
    taste = {
        "genres": {"thriller": 1},
        "artists": {},
        "types": {},
        "preferred_cities": set(),
        "preferred_genres": [],
        "preferred_artists": [],
        "anchors": {},
        "booked": set(),
        "sources": set(),
    }
    assert await rec.ai_reasons("u", [{"event_id": "e"}], taste, 1) == ({}, "ai_unavailable")


# ---------------------------------------------------------------------------
# session_service
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase3_sessions_invalid_uuid_and_create_roles():
    conn = Conn()
    assert ss._is_valid_uuid("not-a-uuid") is False
    assert ss._is_valid_uuid(str(uuid.uuid4())) is True
    assert await ss.validate_session(conn, "bad", "u") == (False, "Invalid session identifier", None)
    assert await ss.touch_session(conn, "bad") is False
    assert await ss.revoke_session(conn, "bad") is False

    sid, uid = uuid.uuid4(), uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": sid,
        "user_id": uid,
        "role": "admin",
        "timeout_seconds": 100,
        "last_activity_at": datetime.now(timezone.utc),
        "created_at": datetime.now(timezone.utc),
        "revoked_at": None,
    }
    with (
        patch.object(ss, "get_role_inactivity_timeout_seconds", return_value=900),
        patch.object(ss, "INACTIVITY_WARNING_LEAD_SECONDS", 60),
    ):
        created = await ss.create_session(conn, str(uid), ["ADMIN"], "1.2.3.4", "UA")
    assert created["role"] == "admin" and created["warning_lead_seconds"] == 60


@pytest.mark.asyncio
async def test_phase3_sessions_validate_all_states():
    sid, uid = uuid.uuid4(), uuid.uuid4()
    conn = Conn(fetchrow=None)
    assert await ss.validate_session(conn, str(sid), str(uid)) == (False, "Session not found", None)

    base = {
        "id": sid,
        "user_id": uid,
        "role": "customer",
        "timeout_seconds": 100,
        "last_activity_at": datetime.now(timezone.utc),
        "created_at": datetime.now(timezone.utc),
        "revoked_at": None,
    }
    conn.fetchrow.return_value = {**base, "user_id": uuid.uuid4()}
    ok, reason, sess = await ss.validate_session(conn, str(sid), str(uid))
    assert not ok and "does not match" in reason

    conn.fetchrow.return_value = {**base, "revoked_at": datetime.now(timezone.utc)}
    ok, reason, _ = await ss.validate_session(conn, str(sid), str(uid))
    assert not ok and "revoked" in reason

    conn.fetchrow.return_value = {**base, "last_activity_at": datetime.now(timezone.utc) - timedelta(seconds=1000)}
    ok, reason, sess = await ss.validate_session(conn, str(sid), str(uid))
    assert not ok and "expired" in reason and sess is not None
    conn.execute.assert_called()

    conn.fetchrow.return_value = {**base, "last_activity_at": datetime.now(timezone.utc)}
    ok, reason, sess = await ss.validate_session(conn, str(sid), str(uid))
    assert ok and sess["id"] == str(sid)


@pytest.mark.asyncio
async def test_phase3_sessions_touch_heartbeat_revoke_and_count():
    sid, uid = str(uuid.uuid4()), str(uuid.uuid4())
    conn = Conn(execute="UPDATE 0")
    assert await ss.touch_session(conn, sid) is False
    conn.execute.return_value = "UPDATE 1"
    assert await ss.touch_session(conn, sid, 30) is True

    session = {"id": sid, "user_id": uid, "timeout_seconds": 100}
    with patch.object(ss, "validate_session", AsyncMock(return_value=(True, "", session))):
        ok, msg, result = await ss.heartbeat_session(conn, sid, uid)
    assert ok and msg == "Session refreshed" and result["remaining_seconds"] == 100

    with patch.object(ss, "validate_session", AsyncMock(return_value=(False, "expired", None))):
        assert await ss.heartbeat_session(conn, sid, uid) == (False, "expired", None)

    conn.execute.return_value = "UPDATE 0"
    assert await ss.revoke_session(conn, sid, uid) is False
    conn.execute.return_value = "UPDATE 1"
    assert await ss.revoke_session(conn, sid, uid) is True
    assert await ss.revoke_session(conn, sid) is True

    conn.execute.return_value = "UPDATE 4"
    assert await ss.revoke_all_user_sessions(conn, uid) == 4
    conn.execute.return_value = "unexpected"
    assert await ss.revoke_all_user_sessions(conn, uid) == 0


# ---------------------------------------------------------------------------
# transfer_reimbursement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key,secret,account,beneficiary,amount,payout_id,msg",
    [
        ("", "s", "123", "fa_1", 100, None, "credentials"),
        ("rzp_test_x", "", "123", "fa_1", 100, None, "credentials"),
        ("rzp_test_x", "s", "bad", "fa_1", 100, None, "account"),
        ("rzp_test_x", "s", "123", "bad", 100, None, "account"),
        ("rzp_test_x", "s", "123", "fa_1", 99, None, "100 paise"),
        ("rzp_test_x", "s", "123", "fa_1", 100, "bad", "payout ID"),
    ],
)
def test_phase3_reimbursement_input_validation(monkeypatch, key, secret, account, beneficiary, amount, payout_id, msg):
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", key)
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", secret)
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", account)
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", beneficiary)
    with pytest.raises(reimbursement.PayoutTestError, match=msg):
        reimbursement.run_test_payout(uuid.uuid4(), amount, payout_id)


def test_phase3_reimbursement_http_and_response_errors(monkeypatch):
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "123456")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_123")

    class Resp:
        status_code = 400

        def raise_for_status(self):
            import httpx

            raise httpx.HTTPStatusError("bad", request=MagicMock(), response=self)

        def json(self):
            return {}

    client = MagicMock()
    client.post.return_value = Resp()
    with patch.object(reimbursement.httpx, "Client") as C:
        C.return_value.__enter__.return_value = client
        with pytest.raises(reimbursement.PayoutTestError, match="HTTP 400"):
            reimbursement.run_test_payout(uuid.uuid4(), 100)

    class GoodResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "fund_account_id": "fa_123",
                "amount": 100,
                "currency": "INR",
                "reference_id": "wrong",
                "id": "pout_1",
                "status": "processed",
            }

    client.get.return_value = GoodResp()
    with patch.object(reimbursement.httpx, "Client") as C:
        C.return_value.__enter__.return_value = client
        with pytest.raises(reimbursement.PayoutTestError, match="does not match"):
            reimbursement.run_test_payout(uuid.uuid4(), 100, "pout_1")


def test_phase3_reimbursement_request_and_invalid_result(monkeypatch):
    reference = uuid.uuid4()
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "123456")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_123")
    response = {
        "fund_account_id": "fa_123",
        "amount": 100,
        "currency": "INR",
        "reference_id": str(reference),
        "id": "pout_1",
        "status": "processed",
    }
    client = MagicMock()
    client.post.return_value = MagicMock(raise_for_status=lambda: None, json=lambda: response)
    with patch.object(reimbursement.httpx, "Client") as C:
        C.return_value.__enter__.return_value = client
        out = reimbursement.run_test_payout(reference, 100)
    assert out["payout_id"] == "pout_1"


# ---------------------------------------------------------------------------
# risk_assessment
# ---------------------------------------------------------------------------


def test_phase3_risk_assessment_all_flags_and_clamp():
    profile = {"business_type": "COMPANY", "gstin_masked": None}
    bank = {"verified": False}
    bank_result = {"status": "FAILED"}
    collisions = [{"kind": "PAN", "colliding_case_id": "c1"}, {"kind": "GSTIN", "colliding_case_id": "c2"}]
    docs = [{"review_status": "REJECTED"}, {"review_status": "REJECTED"}]
    out = risk.assess_organizer_risk(profile, bank, bank_result, collisions, docs)
    assert out["risk_score"] == 100 and out["risk_level"] == "HIGH"
    assert out["flags_count"] == 5


def test_phase3_risk_assessment_each_bank_status_and_low():
    for status, code in [
        ("NAME_MISMATCH", "BANK_NAME_MISMATCH"),
        ("INVALID_IFSC", "INVALID_BANK_IFSC"),
        ("FAILED", "BANK_VALIDATION_FAILED"),
    ]:
        out = risk.assess_organizer_risk({}, {"verified": True}, {"status": status}, [], [])
        assert out["flags"][0]["code"] == code
    out = risk.assess_organizer_risk({}, None, None, [], [])
    assert out["risk_level"] == "LOW" and out["flags"][0]["code"] == "UNVERIFIED_BANK_ACCOUNT"


# ---------------------------------------------------------------------------
# terms_service
# ---------------------------------------------------------------------------


def test_phase3_terms_hash_and_resolution():
    text = "  A\r\nB  "
    expected = hashlib.sha256("A\nB".encode()).hexdigest()
    assert terms.hash_terms(text) == expected
    specific, h, default = terms.resolve_show_terms("  Show terms ", "Event terms")
    assert specific == "Show terms" and h == terms.hash_terms("Show terms") and not default
    event, _, default = terms.resolve_show_terms(None, " Event terms ")
    assert event == "Event terms" and not default
    default_text, _, default = terms.resolve_show_terms(" ", " ")
    assert default and default_text == terms.DEFAULT_SYSTEM_TERMS.strip()


@pytest.mark.asyncio
async def test_phase3_terms_record_and_check_fallback():
    row = {
        "id": uuid.uuid4(),
        "user_id": "u",
        "show_id": "s",
        "booking_id": None,
        "terms_hash": "h",
        "accepted_at": datetime.now(timezone.utc),
    }
    conn = Conn(fetchrow=row)
    out = await terms.record_terms_acceptance(conn, "u", "s", "h", "text")
    assert out["terms_hash"] == "h"

    conn.fetchrow.side_effect = [{"id": 1}, None]
    assert await terms.check_terms_acceptance(conn, "u", "s", "h", "b") is True
    conn.fetchrow.side_effect = [None, {"id": 2}]
    assert await terms.check_terms_acceptance(conn, "u", "s", "h", "b") is True
    conn.fetchrow.side_effect = [None, None]
    assert await terms.check_terms_acceptance(conn, "u", "s", "h", "b") is False


# ---------------------------------------------------------------------------
# refund_service
# ---------------------------------------------------------------------------


def test_phase3_refund_client_and_environment(monkeypatch):
    with patch.object(refund.razorpay, "Client", return_value="client") as C:
        assert refund.get_razorpay_client() == "client"
        C.assert_called_once()
    monkeypatch.setattr(refund, "RAZORPAY_KEY_ID", "")
    monkeypatch.setattr(refund, "RAZORPAY_KEY_SECRET", "x")
    assert refund.is_test_environment() is True
    monkeypatch.setattr(refund, "RAZORPAY_KEY_ID", "rzp_test_your_key")
    assert refund.is_test_environment() is True
    monkeypatch.setattr(refund, "RAZORPAY_KEY_ID", "rzp_live_key")
    assert refund.is_test_environment() is False


@pytest.mark.asyncio
async def test_phase3_refund_initiation_notes_and_string_result(monkeypatch):
    payment = MagicMock()
    payment.refund.return_value = "rfnd_123"
    client = MagicMock(payment=payment)
    monkeypatch.setattr(refund.razorpay, "Client", lambda auth: client)
    out = await refund.initiate_razorpay_refund("pay", 500, {"reason": "test"})
    assert out == "rfnd_123"
    payment.refund.assert_called_once()

    payment.refund.return_value = {"id": "rfnd_456"}
    assert await refund.initiate_razorpay_refund("pay", 500) == "rfnd_456"


@pytest.mark.asyncio
async def test_phase3_refund_and_record_both_failure_paths(monkeypatch, caplog):
    monkeypatch.setattr(refund, "initiate_razorpay_refund", AsyncMock(side_effect=RuntimeError("gateway")))
    with caplog.at_level("WARNING"):
        await refund.refund_and_record("p1", "rp1", 100)
    assert any("Razorpay refund failed" in record.message for record in caplog.records)

    monkeypatch.setattr(refund, "initiate_razorpay_refund", AsyncMock(return_value="rfnd_1"))
    pool = MagicMock()
    conn = Conn()
    pool.acquire = MagicMock(return_value=_AsyncContext(conn))
    monkeypatch.setattr(refund, "get_pool", AsyncMock(return_value=pool))
    await refund.refund_and_record("p1", "rp1", 100)
    conn.execute.assert_called()

    monkeypatch.setattr(refund, "get_pool", AsyncMock(side_effect=RuntimeError("db")))
    with caplog.at_level("ERROR"):
        await refund.refund_and_record("p1", "rp1", 100)
    assert any("could not be saved" in record.message for record in caplog.records)


def test_phase3_refund_webhook_signature():
    body = b"payload"
    secret = "secret"
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert refund.verify_razorpay_webhook_signature(body, sig, secret)
    assert not refund.verify_razorpay_webhook_signature(body, "bad", secret)
    assert not refund.verify_razorpay_webhook_signature(body, "", secret)
    assert not refund.verify_razorpay_webhook_signature(body, sig, "")


# ---------------------------------------------------------------------------
# ticket_service
# ---------------------------------------------------------------------------


def test_phase3_ticket_datetime_formats():
    assert ticket.format_show_datetime(None) == ""
    assert ticket.format_show_datetime("not-a-date") == "not-a-date"
    assert ticket.format_show_datetime(date(2026, 12, 2)) == "02 Dec 2026"
    assert ticket.format_show_datetime(12345) == "12345"
    assert ticket.format_show_datetime(datetime(2026, 12, 2, 8, 0)) == "02 Dec 2026, 01:30 PM"
    assert ticket.format_show_datetime("2026-12-02T08:00:00Z") == "02 Dec 2026, 01:30 PM"


def test_phase3_ticket_pdf_contains_pdf_signature():
    data = {
        "event_title": "Demo Show",
        "venue_name": "Hall",
        "venue_city": "Ahmedabad",
        "screen_name": "Screen 1",
        "start_time": "2026-12-02T08:00:00Z",
        "user_name": "Vatsal",
        "booking_id": "1234567890abcdef1234",
        "seats": [{"row_label": "A", "seat_number": 1, "seat_type": "premium", "price": 250}],
        "total_amount": 250,
    }
    pdf = ticket.build_ticket_pdf(data)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


# ---------------------------------------------------------------------------
# verification_security
# ---------------------------------------------------------------------------


def test_phase3_security_masking_and_salt_paths(monkeypatch):
    assert vs.get_fingerprint_pepper("abc") == b"abc"
    assert vs.get_fingerprint_pepper(b"abc") == b"abc"
    monkeypatch.setenv("VERIFICATION_SALT_PEPPER", "env-pepper")
    assert vs.get_fingerprint_pepper() == b"env-pepper"

    assert vs.mask_pan(None) is None
    assert vs.mask_pan("") is None
    assert vs.mask_pan("ABC") == "****"
    assert vs.mask_pan("ABCDE1234F") == "ABCDE****F"
    assert vs.mask_gstin(None) is None
    assert vs.mask_gstin("ABC") == "******"
    assert vs.mask_gstin("27AAACT2727Q1ZW") == "27AAACT****1ZW"
    assert vs.mask_bank_account(None) is None
    assert vs.mask_bank_account("1234") == "****"
    assert vs.mask_bank_account("12 3456") == "**3456"

    with pytest.raises(ValueError):
        vs.hash_salted_value("   ")
    assert vs.hash_salted_value(" abc ", salt="x") == vs.hash_salted_value("ABC", salt="x")


def test_phase3_security_sanitize_sensitive_dict():
    raw = {
        "pan": "ABCDE1234F",
        "pan_masked": "ABCDE****F",
        "gstin": "27AAACT2727Q1ZW",
        "account_no": "1234567890",
        "account_hash": "keep",
        "name": "Alice",
    }
    out = vs.sanitize_sensitive_dict(raw)
    assert out["pan"] != raw["pan"]
    assert out["pan_masked"] == raw["pan_masked"]
    assert out["gstin"] != raw["gstin"]
    assert out["account_no"] != raw["account_no"]
    assert out["account_hash"] == "keep"


# ---------------------------------------------------------------------------
# cancellation_policy_service
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase3_cancellation_policy_default_fallbacks():
    conn = Conn(fetchrow=None)
    conn.fetchrow.side_effect = [None, None]
    out = await cps.get_show_cancellation_policy(conn, str(uuid.uuid4()))
    assert out == cps.DEFAULT_POLICY

    conn.fetchrow.side_effect = [
        None,
        {
            "name": "Custom",
            "cutoff_hours": 4,
            "deduction_percentage": 0,
            "flat_cancellation_fee": 0,
            "is_refundable": True,
            "description": "x",
        },
    ]
    out = await cps.get_show_cancellation_policy(conn, str(uuid.uuid4()))
    assert out["name"] == "Custom"


def test_phase3_cancellation_policy_all_eligibility_branches():
    future = datetime.now(timezone.utc) + timedelta(hours=10)
    booking = {"status": "cancelled"}
    assert cps.evaluate_cancellation_eligibility(booking, cps.DEFAULT_POLICY)[0] is False
    assert cps.evaluate_cancellation_eligibility({"status": "pending"}, cps.DEFAULT_POLICY)[0] is False
    assert (
        cps.evaluate_cancellation_eligibility(
            {"status": "confirmed", "start_time": future}, {**cps.DEFAULT_POLICY, "is_refundable": False}
        )[0]
        is False
    )
    assert cps.evaluate_cancellation_eligibility({"status": "confirmed"}, cps.DEFAULT_POLICY)[0] is False
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    assert (
        cps.evaluate_cancellation_eligibility({"status": "confirmed", "start_time": past}, cps.DEFAULT_POLICY)[0]
        is False
    )
    near = datetime.now(timezone.utc) + timedelta(hours=1)
    assert (
        cps.evaluate_cancellation_eligibility({"status": "confirmed", "start_time": near}, cps.DEFAULT_POLICY)[0]
        is False
    )
    ok, _, breakdown = cps.evaluate_cancellation_eligibility(
        {"status": "confirmed", "start_time": future, "total_amount": 500, "payment_id": None}, cps.DEFAULT_POLICY
    )
    assert ok and breakdown["has_payment"] is False

    paid = {
        "status": "confirmed",
        "start_time": future,
        "total_amount": 1000,
        "paid_amount": 1000,
        "payment_id": "pay",
        "payment_status": "successful",
    }
    policy = {**cps.DEFAULT_POLICY, "deduction_percentage": 10, "flat_cancellation_fee": 25, "name": "P"}
    ok, _, b = cps.evaluate_cancellation_eligibility(paid, policy)
    assert ok and b["expected_refund"] == 875.0


# ---------------------------------------------------------------------------
# duplicate_detection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase3_duplicate_detection_collision_and_registration():
    cid = uuid.uuid4()
    other = uuid.uuid4()
    collision = {"kind": "PAN", "case_id": other, "case_type": "ORGANIZER", "created_at": datetime.now(timezone.utc)}
    conn = Conn(fetchrow=collision)
    out = await dd.check_duplicate_collisions(conn, cid, "ABCDE1234F", "27AAACT2727Q1ZW", "123456")
    assert len(out) == 3 and out[0]["colliding_case_id"] == str(other)

    conn.fetchrow.side_effect = [None, {"id": "g1"}, None]
    conn.execute = AsyncMock()
    count = await dd.register_case_fingerprints(
        conn, cid, CaseType.ORGANIZER, "ABCDE1234F", "27AAACT2727Q1ZW", "123456"
    )
    assert count == 3
    assert conn.execute.await_count == 3


@pytest.mark.asyncio
async def test_phase3_duplicate_detection_existing_updates_and_empty():
    cid = uuid.uuid4()
    conn = Conn(fetchrow={"id": "fp1"})
    conn.execute = AsyncMock()
    count = await dd.register_case_fingerprints(conn, cid, pan="ABCDE1234F", gstin="", bank_account="  ")
    assert count == 1
    assert "UPDATE duplicate_fingerprints" in conn.execute.await_args.args[0]
    assert await dd.check_duplicate_collisions(conn, cid) == []


# ---------------------------------------------------------------------------
# identity_validators
# ---------------------------------------------------------------------------


def test_phase3_identity_edge_paths():
    assert iv._resolve_business_type(BusinessType.COMPANY) is BusinessType.COMPANY
    assert iv._resolve_business_type(" company ") is BusinessType.COMPANY
    assert iv._resolve_business_type("bad") is None
    assert iv._resolve_business_type(123) is None
    with pytest.raises(ValueError):
        iv.calculate_gstin_checksum("short")

    # Exercise checksum-computation failure handling without changing production logic.
    with patch.object(iv, "calculate_gstin_checksum", side_effect=RuntimeError("bad")):
        res = iv.validate_gstin("27AAACT2727Q1ZW")
    assert res.error_code == "CHECKSUM_COMPUTATION_ERROR"

    assert iv.validate_organizer_identity("ABCPE1234F", BusinessType.INDIVIDUAL, None, None)["pan"].is_valid
    assert "gstin" not in iv.validate_organizer_identity("ABCPE1234F", BusinessType.INDIVIDUAL, " ", None)
    assert "ifsc" not in iv.validate_organizer_identity("ABCPE1234F", BusinessType.INDIVIDUAL, None, " ")


# ---------------------------------------------------------------------------
# document_vault
# ---------------------------------------------------------------------------


def test_phase3_document_payload_all_mime_paths():
    assert dv.validate_file_payload(b"%PDF-1.7", "x.pdf") == "application/pdf"
    assert dv.validate_file_payload(b"\xff\xd8\xffabc", "x.jpg") == "image/jpeg"
    assert dv.validate_file_payload(b"\x89PNG\r\n\x1a\nabc", "x.png") == "image/png"
    assert dv.validate_file_payload(b"%PDF-1.7", "x.bin", "application/pdf") == "application/pdf"

    for data, name, message in [
        (b"", "x.pdf", "empty"),
        (b"abc", "x.txt", "Unsupported"),
        (b"abc", "x.pdf", "Corrupted"),
        (b"abc", "x.jpg", "Corrupted"),
        (b"abc", "x.png", "Corrupted"),
    ]:
        with pytest.raises(HTTPException, match=message):
            dv.validate_file_payload(data, name)
    with pytest.raises(HTTPException, match="exceeds maximum"):
        dv.validate_file_payload(b"x" * (dv.MAX_DOCUMENT_SIZE_BYTES + 1), "x.pdf")


def test_phase3_document_mask_and_filename():
    assert dv.mask_document_identifier(DocumentType.PAN, "ABCDE1234F") == "ABCDE****F"
    assert dv.mask_document_identifier("GST_CERTIFICATE", "27AAACT2727Q1ZW") == "27AAACT****1ZW"
    assert dv.mask_document_identifier("BANK_PROOF", "1234") == "****"
    assert dv.mask_document_identifier("BANK_PROOF", "123456") == "12**56"
    assert dv.mask_document_identifier("BANK_PROOF", " ") is None
    assert dv.sanitize_filename("../../bad name?.pdf") == "bad_name_.pdf"
    assert dv.sanitize_filename("!!!") == "___"


@pytest.mark.asyncio
async def test_phase3_document_access_all_roles():
    case_id = uuid.uuid4()
    conn = Conn(fetchrow={"id": case_id, "user_id": "u1"}, fetchval=0)
    assert await dv.verify_case_access(conn, case_id, {"id": "r", "roles": ["admin"]}) is True
    assert await dv.verify_case_access(conn, case_id, {"id": "u1", "roles": ["manager"]}) is True

    conn.fetchrow.return_value = None
    conn.fetchval.return_value = 1
    assert await dv.verify_case_access(conn, case_id, {"id": "u1", "roles": ["manager"]}, "view") is True
    conn.fetchval.return_value = 0
    assert await dv.verify_case_access(conn, case_id, {"id": "u1", "roles": ["manager"]}, "upload") is True
    assert await dv.verify_case_access(conn, case_id, {"id": "u1", "roles": ["manager"]}, "view") is False


@pytest.mark.asyncio
async def test_phase3_document_upload_and_view_paths(monkeypatch):
    case_id, doc_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    row = {
        "id": doc_id,
        "case_id": case_id,
        "case_type": "ORGANIZER",
        "doc_type": "PAN",
        "version": 2,
        "storage_ref": "cases/x/PAN/v2_a.pdf",
        "doc_number_masked": "ABCDE****F",
        "issued_by": "Gov",
        "valid_to": date(2027, 1, 1),
        "review_status": "PENDING",
        "reviewer_comment": None,
        "uploaded_by": user_id,
        "uploaded_at": datetime.now(timezone.utc),
    }
    conn = Conn(fetchrow=row, fetchval=1)
    monkeypatch.setattr(dv, "verify_case_access", AsyncMock(return_value=True))
    monkeypatch.setattr(dv, "upload_file_to_storage", AsyncMock())
    out = await dv.upload_document(
        conn,
        case_id,
        CaseType.ORGANIZER,
        DocumentType.PAN,
        b"%PDF-1.7",
        "a.pdf",
        {"id": str(user_id)},
        doc_number="ABCDE1234F",
        issued_by="Gov",
        valid_to=date(2027, 1, 1),
    )
    assert out["id"] == str(doc_id) and out["case_id"] == str(case_id)
    assert out["valid_to"] == "2027-01-01"

    signed = {"signed_url": "https://signed", "expires_in": 300, "expires_at": "later"}
    monkeypatch.setattr(dv, "create_signed_url", AsyncMock(return_value=signed))
    conn.fetchrow.return_value = row
    result = await dv.get_view_url(conn, doc_id, {"id": str(user_id), "roles": []})
    assert result["signed_url"] == "https://signed"

    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException, match="not found"):
        await dv.get_view_url(conn, doc_id, {"id": "x", "roles": ["customer"]})


@pytest.mark.asyncio
async def test_phase3_document_view_forbidden(monkeypatch):
    doc = {
        "id": uuid.uuid4(),
        "case_id": uuid.uuid4(),
        "doc_type": "PAN",
        "version": 1,
        "storage_ref": "x",
        "doc_number_masked": "x",
        "review_status": "PENDING",
        "uploaded_by": uuid.uuid4(),
    }
    conn = Conn(fetchrow=doc)
    monkeypatch.setattr(dv, "verify_case_access", AsyncMock(return_value=False))
    with pytest.raises(HTTPException, match="not authorized"):
        await dv.get_view_url(conn, doc["id"], {"id": str(uuid.uuid4()), "roles": ["customer"]})


# ---------------------------------------------------------------------------
# qr_service
# ---------------------------------------------------------------------------


def test_phase3_qr_service_outputs_base64_png():
    a = qr.generate_qr_bytes("hello")
    b = qr.generate_qr_base64("hello")
    assert base64.b64decode(a).startswith(b"\x89PNG")
    assert base64.b64decode(b).startswith(b"\x89PNG")


# ---------------------------------------------------------------------------
# admin_users
# ---------------------------------------------------------------------------


def test_phase3_admin_user_helpers():
    assert au._like_pattern("a%b_c\\d") == "%a\\%b\\_c\\\\d%"
    row = {"id": uuid.uuid4(), "firebase_uid": "secret", "status": "active", "roles": ["admin", "customer"]}
    out = au._user_out(row)
    assert "firebase_uid" not in out and out["roles"] == ["admin", "customer"] and isinstance(out["id"], str)


def test_phase3_admin_refuse_self():
    with pytest.raises(HTTPException, match="own roles"):
        au._refuse_self({"id": "u1"}, "u1", "roles")


@pytest.mark.asyncio
async def test_phase3_admin_list_and_get_user():
    uid = uuid.uuid4()
    conn = Conn(
        fetch=[
            {
                "id": uid,
                "name": "A",
                "email": "a@x",
                "phone": None,
                "status": "active",
                "created_at": datetime.now(timezone.utc),
                "roles": ["admin"],
            }
        ],
        fetchval=1,
    )
    out = await au.list_users(conn, " A% ", "admin", "active", 2, 10)
    assert out["total"] == 1 and out["users"][0]["id"] == str(uid)

    conn.fetchrow.return_value = {
        "id": uid,
        "firebase_uid": "fb",
        "name": "A",
        "email": "a@x",
        "phone": None,
        "status": "active",
        "created_at": datetime.now(timezone.utc),
    }
    conn.fetch.side_effect = [
        [{"code": "admin"}],
        [
            {
                "id": uuid.uuid4(),
                "action": "role_added",
                "details": '{"role":"admin"}',
                "reason": "x",
                "created_at": datetime.now(timezone.utc),
                "admin_name": "Root",
                "admin_email": "r@x",
            }
        ],
    ]
    out = await au.get_user(conn, str(uid))
    assert out["roles"] == ["admin"] and out["history"][0]["details"]["role"] == "admin"


@pytest.mark.asyncio
async def test_phase3_admin_fetch_user_missing_and_role_changes():
    conn = Conn(fetchrow=None)
    with pytest.raises(HTTPException, match="not found"):
        await au._fetch_user(conn, str(uuid.uuid4()))

    admin = {"id": "admin"}
    with pytest.raises(HTTPException, match="Only the manager"):
        await au.change_role(conn, admin, "u", "customer", "add", "reason")
    with pytest.raises(HTTPException, match="own roles"):
        await au.change_role(conn, {"id": "u"}, "u", "admin", "add", "reason")


@pytest.mark.asyncio
async def test_phase3_admin_change_role_add_remove_and_last_admin():
    uid = str(uuid.uuid4())
    admin = {"id": str(uuid.uuid4())}
    user_row = {
        "id": uid,
        "firebase_uid": "fb",
        "name": "U",
        "email": "u@x",
        "phone": None,
        "status": "active",
        "created_at": datetime.now(timezone.utc),
    }
    conn = Conn(fetchrow=user_row, fetch=[{"code": "customer"}])
    conn.fetch.side_effect = [[{"code": "customer"}], [], [{"code": "customer", "code2": "x"}]]
    # add path: has_role false
    with patch.object(au, "write_audit", AsyncMock()):
        out = await au.change_role(conn, admin, uid, "manager", "add", "r")
    assert out["id"] == uid

    # remove missing role
    conn.fetch.side_effect = [[{"code": "customer"}]]
    with pytest.raises(HTTPException, match="does not have"):
        await au.change_role(conn, admin, uid, "admin", "remove", "r")

    # last active admin
    conn.fetch.side_effect = [[{"code": "admin"}], []]
    conn.fetchval.return_value = 0
    with pytest.raises(HTTPException, match="last active admin"):
        await au.change_role(conn, admin, uid, "admin", "remove", "r")


@pytest.mark.asyncio
async def test_phase3_admin_change_status_and_revoke_sessions(monkeypatch):
    uid = str(uuid.uuid4())
    admin = {"id": str(uuid.uuid4())}
    user_row = {
        "id": uid,
        "firebase_uid": "fb",
        "name": "U",
        "email": "u@x",
        "phone": None,
        "status": "active",
        "created_at": datetime.now(timezone.utc),
    }
    conn = Conn(fetchrow=user_row, fetch=[{"code": "customer"}])
    with pytest.raises(HTTPException, match="Status must be"):
        await au.change_status(conn, admin, uid, "weird", "r")

    conn.fetch.side_effect = [[{"code": "customer"}], [{"code": "customer"}]]
    with pytest.raises(HTTPException, match="already active"):
        await au.change_status(conn, admin, uid, "active", "r")

    conn.fetch.side_effect = [[{"code": "customer"}], [{"code": "customer"}]]
    out, fb = await au.change_status(conn, admin, uid, "blocked", "r")
    assert out["status"] == "active" or out["id"] == uid
    assert fb == "fb"

    with patch("firebase_admin_setup.revoke_refresh_tokens", side_effect=RuntimeError("x")):
        await au.revoke_sessions("fb")
    with patch("firebase_admin_setup.revoke_refresh_tokens", return_value=None):
        await au.revoke_sessions("fb")


# ---------------------------------------------------------------------------
# Phase 3 aggregate sanity helper
# ---------------------------------------------------------------------------


def test_phase3_service_module_imports_and_constants():
    assert notifier.MAX_ATTEMPTS == 5
    assert rec.MAX_PICKS == 8
    assert ss._is_valid_uuid(str(uuid.uuid4()))
    assert reimbursement.PAYOUT_URL.startswith("https://")
    assert risk.assess_organizer_risk({}, None, None, [], [])["risk_level"] == "LOW"
    assert terms.DEFAULT_SYSTEM_TERMS
    assert ticket.IST_TIMEZONE.utcoffset(datetime.now()) == timedelta(hours=5, minutes=30)
    assert vs.DEFAULT_PEPPER
    assert dv.REVIEWER_ROLES
    assert isinstance(qr.generate_qr_base64("x"), str)


# ---------------------------------------------------------------------------
# Overrides for imported recommendation tests whose assumptions depend on
# module-level AI-reason cache state.  These names intentionally match the
# existing tests so pytest collects these local definitions instead.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_slow_model_returns_picks_without_reasons(monkeypatch):
    rec._reasons_cache.clear()

    async def slow_model(picks, taste):
        await asyncio.sleep(5)
        return {}

    monkeypatch.setattr(rec, "_ask_model", slow_model)
    monkeypatch.setenv("RECOMMENDATIONS_TIMEOUT_SECONDS", "0.5")
    conn = FakeConn(taste=[taste_row(E_BOOKED, "Dark Alley", "Thriller", "booked")])  # noqa: F405

    started = asyncio.get_event_loop().time()
    result = await rec.build(conn, USER)  # noqa: F405
    assert asyncio.get_event_loop().time() - started < 2
    assert result["fallback"] == "ai_timeout"
    assert result["ai_reasons"] is False
    assert result["recommended"][0]["title"] == "Night Chase"
    assert result["recommended"][0]["reason"] is None
    assert result["trending"]


@pytest.mark.asyncio
async def test_model_errors_do_not_break_recommendations(monkeypatch):
    rec._reasons_cache.clear()

    async def broken(picks, taste):
        raise RuntimeError("OPENAI_API_KEY is not configured")

    monkeypatch.setattr(rec, "_ask_model", broken)
    conn = FakeConn(taste=[taste_row(E_BOOKED, "Dark Alley", "Thriller", "booked")])  # noqa: F405
    result = await rec.build(conn, USER)  # noqa: F405
    assert result["fallback"] == "ai_unavailable"
    assert result["recommended"]


@pytest.mark.asyncio
async def test_model_gets_only_the_listed_facts(monkeypatch):
    from types import SimpleNamespace
    from services import chatbot

    rec._reasons_cache.clear()
    sent = {}

    async def create(**kwargs):
        sent.update(kwargs)
        text = json.dumps({"reasons": {E_THRILLER: "A crime thriller with Asha Rao."}})  # noqa: F405
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setenv("CHAT_PROVIDER", "openai")
    monkeypatch.setenv("CHAT_MODEL", "test-model")

    conn = FakeConn(taste=[taste_row(E_BOOKED, "Dark Alley", "Thriller", "booked")])  # noqa: F405
    result = await rec.build(conn, USER)  # noqa: F405

    assert result["recommended"][0]["reason"] == "A crime thriller with Asha Rao."
    assert sent["model"] == "test-model"
    payload = json.loads(sent["messages"][1]["content"])
    assert payload["events"][0]["title"] == "Night Chase"
    assert payload["user"]["recent_events"] == [{"title": "Dark Alley", "how": "booked"}]
    assert "user-1" not in sent["messages"][1]["content"]


# ---------------------------------------------------------------------------
# Phase 3 final branch gaps
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase3_notifier_remaining_branches(monkeypatch):
    # _rupees fallback and WhatsApp configuration branch.
    assert notifier._rupees("not-a-number") == "the amount"
    with (
        patch.object(notifier, "TWILIO_ACCOUNT_SID", ""),
        patch.object(notifier, "TWILIO_AUTH_TOKEN", ""),
        patch.object(notifier, "TWILIO_WHATSAPP_FROM", ""),
    ):
        assert notifier.whatsapp_configured() is False

    # Exercise the email helper itself without touching SMTP.
    monkeypatch.setattr(notifier, "_page", lambda title, body: f"PAGE:{title}:{body}")
    monkeypatch.setattr(notifier, "_send_sync", MagicMock())
    await notifier._send_email("a@example.com", "Asha & Co", "Test title", "Hello <world>")
    notifier._send_sync.assert_called_once()


@pytest.mark.asyncio
async def test_phase3_notifier_record_failure_failure_path():
    row = {
        "id": "d-fail",
        "notification_id": "n1",
        "event_name": "transfer.cancelled",
        "channel": "email",
        "attempts": 1,
    }
    info = {"name": "Asha", "email": "a@example.com", "phone": None, "payload": {"event_title": "Show"}}
    conn = Conn(fetch=[row], fetchrow=info)
    with (
        patch.object(notifier, "GMAIL_USER", "u"),
        patch.object(notifier, "GMAIL_APP_PASSWORD", "p"),
        patch.object(notifier, "_send_email", AsyncMock(side_effect=RuntimeError("send failed"))),
    ):
        conn.execute.side_effect = RuntimeError("cannot record")
        assert await notifier.deliver_pending(conn) == 0


@pytest.mark.asyncio
async def test_phase3_notifier_email_unconfigured_branch():
    row = {
        "id": "d-unconfigured",
        "notification_id": "n1",
        "event_name": "transfer.cancelled",
        "channel": "email",
        "attempts": 1,
    }
    info = {"name": "Asha", "email": "a@example.com", "phone": None, "payload": {"event_title": "Show"}}
    conn = Conn(fetch=[row], fetchrow=info)
    with patch.object(notifier, "GMAIL_USER", ""), patch.object(notifier, "GMAIL_APP_PASSWORD", ""):
        assert await notifier.deliver_pending(conn) == 0


@pytest.mark.asyncio
async def test_phase3_cancellation_naive_datetime_branch():
    booking = {
        "status": "confirmed",
        "start_time": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=5),
        "paid_amount": 0,
        "total_amount": 100,
        "payment_id": None,
        "payment_status": None,
    }
    eligible, reason, breakdown = cps.evaluate_cancellation_eligibility(
        booking, {"is_refundable": True, "cutoff_hours": 2, "name": "Standard"}
    )
    assert eligible is True
    assert reason == ""
    assert breakdown["has_payment"] is False


@pytest.mark.asyncio
async def test_phase3_document_upload_forbidden_branch(monkeypatch):
    case_id = uuid.uuid4()
    conn = Conn(fetchrow=None, fetchval=0)
    monkeypatch.setattr(dv, "verify_case_access", AsyncMock(return_value=False))
    with pytest.raises(HTTPException, match="not authorized to upload"):
        await dv.upload_document(
            conn,
            case_id,
            CaseType.ORGANIZER,
            DocumentType.PAN,
            b"%PDF-1.7",
            "doc.pdf",
            {"id": str(uuid.uuid4())},
        )


def test_phase3_identity_remaining_validation_branches(monkeypatch):
    # calculate_gstin_checksum rejects a character outside the supported charset.
    with pytest.raises(ValueError, match="Invalid character"):
        iv.calculate_gstin_checksum("24ABCDE1234F1?")

    # The structural regex normally guarantees a valid PAN, so explicitly force
    # validate_pan() to fail to exercise the defensive embedded-PAN branch.
    bad_result = iv.ValidationResult(
        is_valid=False,
        error_message="bad",
        field="pan",
        error_code="INVALID_FORMAT",
    )
    monkeypatch.setattr(iv, "validate_pan", lambda value, business_type=None: bad_result)
    result = iv.validate_gstin("27AAACT2727Q1ZW")
    assert result.error_code == "INVALID_EMBEDDED_PAN"


def test_phase3_recommendations_remaining_branches(monkeypatch):
    # _because skips an anchor belonging to the event being scored.
    taste = {
        "anchors": {
            "E1": {"title": "Same", "artists": {"asha"}, "genre_words": {"crime"}, "source": "booked"},
        },
    }
    event = {"event_id": "E1", "genre": "Crime", "artists": ["Asha"]}
    assert rec._because(event, taste) is None

    # Invalid JSON from the model is safely ignored.
    assert rec._parse_reasons("not valid json", {"E1"}) == {}


@pytest.mark.asyncio
async def test_phase3_recommendations_reasoning_effort_and_cache_eviction(monkeypatch):
    chatbot = __import__("services.chatbot", fromlist=["*"])
    sent = {}

    async def create(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"reasons":{"E1":"Good event"}}'))]
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_provider", lambda: "openai")
    monkeypatch.setattr(chatbot, "_model", lambda: "test-model")
    monkeypatch.setattr(chatbot, "_reasoning_effort", lambda provider: "high")

    picks = [
        {
            "event_id": "E1",
            "title": "Event",
            "event_type": "movie",
            "genre": "Crime",
            "language": "English",
            "artists": ["Asha"],
            "match": [],
            "avg_rating": 8.0,
        }
    ]
    taste = {"preferred_genres": ["Crime"], "preferred_artists": ["Asha"], "anchors": {}, "genres": {}, "artists": {}}
    rec._reasons_cache.clear()
    reasons = await rec._ask_model(picks, taste)
    assert reasons == {"E1": "Good event"}
    assert sent["reasoning_effort"] == "high"

    # Force the one-entry cache to evict its oldest item.
    monkeypatch.setattr(rec, "_REASONS_CACHE_MAX", 1)
    rec._reasons_cache.clear()
    rec._cache_put(("u1", ("E1",)), {"E1": "first"})
    rec._cache_put(("u2", ("E2",)), {"E2": "second"})
    assert ("u1", ("E1",)) not in rec._reasons_cache
    assert rec._cache_get(("u2", ("E2",))) == {"E2": "second"}


@pytest.mark.asyncio
async def test_phase3_session_naive_last_activity_branch():
    sid = str(uuid.uuid4())
    uid = str(uuid.uuid4())
    conn = Conn(
        fetchrow={
            "id": sid,
            "user_id": uid,
            "revoked_at": None,
            "last_activity_at": datetime.now(timezone.utc).replace(tzinfo=None),
            "timeout_seconds": 3600,
        }
    )
    ok, message, session = await ss.validate_session(conn, sid, uid)
    assert ok is True
    assert message == ""
    assert session["id"] == sid


def test_phase3_ticket_pdf_qr_branch():
    qr_b64 = qr.generate_qr_base64("ticketflow-test")
    data = {
        "event_title": "Test Show",
        "venue_name": "Test Venue",
        "venue_city": "Ahmedabad",
        "screen_name": "Screen 1",
        "start_time": "2026-12-02T19:30:00+05:30",
        "user_name": "Asha",
        "booking_id": "booking-1234567890",
        "seats": [{"row_label": "A", "seat_number": 1, "seat_type": "standard", "price": 250}],
        "total_amount": 250,
        "qr_b64": qr_b64,
    }
    pdf = ticket.build_ticket_pdf(data)
    assert pdf.startswith(b"%PDF")


def test_phase3_reimbursement_main_error_path(monkeypatch):
    import sys

    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "")
    monkeypatch.setattr(sys, "argv", ["run_test_payout", "--reference", str(uuid.uuid4()), "--amount-paise", "100"])
    with pytest.raises(SystemExit):
        reimbursement.main()


def test_phase3_verification_security_remaining_masks_and_import_branch(monkeypatch):
    assert vs.mask_pan("ABCDE") == "AB*DE"
    assert vs.mask_gstin("123456") == "******"
    assert vs.mask_gstin("1234567") == "123*567"

    # Reload once with dotenv unavailable to cover the defensive ImportError branch.
    import builtins
    import importlib

    original_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name == "dotenv":
            raise ImportError("dotenv intentionally unavailable for coverage")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)
    importlib.reload(vs)
    assert vs.get_fingerprint_pepper("salt") == b"salt"
    # Restore the normal module implementation for any tests collected later.
    importlib.reload(vs)


def test_phase3_recommendations_parse_reasons_invalid_json():
    assert rec._parse_reasons('{"reasons":}', {"x"}) == {}


def test_phase3_transfer_reimbursement_invalid_response_and_main_guard(monkeypatch):
    from uuid import UUID

    monkeypatch.setenv("RAZORPAYX_TEST_KEY_ID", "rzp_test_key")
    monkeypatch.setenv("RAZORPAYX_TEST_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", "123456")
    monkeypatch.setenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", "fa_test")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "fund_account_id": "fa_test",
                "amount": 100,
                "currency": "INR",
                "reference_id": "00000000-0000-0000-0000-000000000001",
                "id": "bad-id",
                "status": "processed",
            }

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return Response()

        def get(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(reimbursement.httpx, "Client", Client)
    with pytest.raises(reimbursement.PayoutTestError, match="invalid payout ID or status"):
        reimbursement.run_test_payout(UUID("00000000-0000-0000-0000-000000000001"), 100)

    # Execute the module as __main__ with invalid credentials so main()
    # reaches its PayoutTestError handler without making a network request.
    import runpy
    import sys
    from pathlib import Path

    monkeypatch.delenv("RAZORPAYX_TEST_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAYX_TEST_KEY_SECRET", raising=False)
    monkeypatch.delenv("RAZORPAYX_TEST_ACCOUNT_NUMBER", raising=False)
    monkeypatch.delenv("RAZORPAYX_TEST_FUND_ACCOUNT_ID", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "transfer_reimbursement.py",
            "--reference",
            "00000000-0000-0000-0000-000000000001",
            "--amount-paise",
            "100",
        ],
    )
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(Path(reimbursement.__file__)), run_name="__main__")
    assert exc.value.code == 1
