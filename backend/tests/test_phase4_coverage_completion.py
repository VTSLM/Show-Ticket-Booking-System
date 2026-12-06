"""Phase 4 coverage completion tests.

This file intentionally reuses the project's existing focused tests for the
small remaining modules, then adds narrow tests for the branches that are easy
to miss in the final coverage sweep.
"""

from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock
import uuid
import pytest

# Reuse the project's already-written behavioral tests for the Phase 4 modules.
from tests.test_profile import *  # noqa: F401,F403
from tests.test_support import *  # noqa: F401,F403
from tests.test_verification_documents import *  # noqa: F401,F403
from tests.test_venue_verification import *  # noqa: F401,F403
from tests.test_admin_users import *  # noqa: F401,F403
from tests.test_rate_limit import *  # noqa: F401,F403
from tests.test_error_handling import *  # noqa: F401,F403
from tests.test_path_ids import *  # noqa: F401,F403
from tests.test_production_settings import *  # noqa: F401,F403


# ---------------------------------------------------------------------------
# database.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase4_database_get_pool_creates_and_reuses_pool(monkeypatch):
    import database

    database._pool = None
    fake_pool = object()
    create_pool = AsyncMock(return_value=fake_pool)
    monkeypatch.setattr(database.asyncpg, "create_pool", create_pool)
    monkeypatch.setattr(database, "DATABASE_URL", "postgresql://user:pa%24%24@db.example.com:5433/ticketflow")
    monkeypatch.setenv("DATABASE_SSL", "disable")

    first = await database.get_pool()
    second = await database.get_pool()

    assert first is fake_pool
    assert second is fake_pool
    create_pool.assert_awaited_once()
    kwargs = create_pool.await_args.kwargs
    assert kwargs["host"] == "db.example.com"
    assert kwargs["port"] == 5433
    assert kwargs["user"] == "user"
    assert kwargs["password"] == "pa$$"
    assert kwargs["database"] == "ticketflow"
    assert kwargs["ssl"] is False

    database._pool = None


@pytest.mark.asyncio
async def test_phase4_database_get_pool_defaults_port_and_database(monkeypatch):
    import database

    database._pool = None
    fake_pool = object()
    create_pool = AsyncMock(return_value=fake_pool)
    monkeypatch.setattr(database.asyncpg, "create_pool", create_pool)
    monkeypatch.setattr(database, "DATABASE_URL", "postgresql://u:p@db.example.com")
    monkeypatch.setenv("DATABASE_SSL", "disable")

    await database.get_pool()
    kwargs = create_pool.await_args.kwargs
    assert kwargs["port"] == 5432
    assert kwargs["database"] == "postgres"
    database._pool = None


@pytest.mark.asyncio
async def test_phase4_database_close_pool_closes_existing_and_resets(monkeypatch):
    import database

    pool = MagicMock()
    pool.close = AsyncMock()
    database._pool = pool

    await database.close_pool()

    pool.close.assert_awaited_once()
    assert database._pool is None


@pytest.mark.asyncio
async def test_phase4_database_close_pool_is_noop_when_empty():
    import database

    database._pool = None
    await database.close_pool()
    assert database._pool is None


@pytest.mark.asyncio
async def test_phase4_database_get_conn_acquires_and_releases_connection(monkeypatch):
    import database

    conn = object()
    acquire = MagicMock()

    class AcquireCtx:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, exc_type, exc, tb):
            return False

    acquire.return_value = AcquireCtx()
    pool = MagicMock()
    pool.acquire = acquire
    monkeypatch.setattr(database, "get_pool", AsyncMock(return_value=pool))

    yielded = []
    async for value in database.get_conn():
        yielded.append(value)

    assert yielded == [conn]
    acquire.assert_called_once()


# ---------------------------------------------------------------------------
# error_handling.py — non-HTTP scope and response-started exception branches
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase4_error_middleware_passes_non_http_scope_through():
    from error_handling import CatchUnhandledErrors

    app = AsyncMock()
    middleware = CatchUnhandledErrors(app)
    scope = {"type": "websocket", "path": "/ws"}
    receive = AsyncMock()
    send = AsyncMock()

    await middleware(scope, receive, send)

    app.assert_awaited_once_with(scope, receive, send)


@pytest.mark.asyncio
async def test_phase4_error_middleware_reraises_after_response_started():
    from error_handling import CatchUnhandledErrors

    async def failing_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("late failure")

    middleware = CatchUnhandledErrors(failing_app)
    sent = []

    async def send(message):
        sent.append(message)

    with pytest.raises(RuntimeError, match="late failure"):
        await middleware(
            {"type": "http", "method": "GET", "path": "/late"},
            AsyncMock(),
            send,
        )

    assert sent[0]["status"] == 200


# ---------------------------------------------------------------------------
# models/verification.py — remaining schema/validator coverage
# ---------------------------------------------------------------------------


def test_phase4_verification_models_cover_defaults_and_whitespace_validator():
    from models.verification import (
        BankAccountCreate,
        BusinessType,
        CaseType,
        DocumentType,
        NotificationCreate,
        VerificationDocumentCreate,
    )

    uid = uuid.uuid4()
    BankAccountCreate(
        organizer_id=uid,
        holder_name="  Vatsal Mori  ",
        ifsc="  HDFC0001  ",
        account_masked="  ******1234  ",
        account_hash="x" * 32,
    )
    account = BankAccountCreate(
        organizer_id=uid,
        holder_name="  Vatsal Mori  ",
        ifsc="  HDFC0001  ",
        account_masked="  ******1234  ",
        account_hash="x" * 32,
    )
    assert account.holder_name == "Vatsal Mori"
    assert account.ifsc == "HDFC0001"
    assert account.account_masked == "******1234"

    doc = VerificationDocumentCreate(
        case_id=uid,
        case_type=CaseType.ORGANIZER,
        doc_type=DocumentType.PAN,
        storage_ref="vault/pan.pdf",
    )
    assert doc.version == 1

    notification = NotificationCreate(user_id=uid, event_name="ticket.booked")
    assert notification.payload == {}
    assert notification.emailed_at is None
    assert BusinessType.COMPANY.value == "COMPANY"


# ---------------------------------------------------------------------------
# schemas/reviews.py — direct validation/default coverage
# ---------------------------------------------------------------------------


def test_phase4_review_schema_defaults_and_comment_validation():
    from schemas.reviews import CommentCreate, ReviewAuthor, ReviewBase
    from pydantic import ValidationError

    c = CommentCreate(content="  Hello world  ")
    assert c.content == "Hello world"
    assert c.parent_comment_id is None

    with pytest.raises(ValidationError):
        CommentCreate(content="   ")

    base = ReviewBase(
        rating=8.5,
        headline="Good film",
        content="This review body is long enough for validation.",
    )
    assert base.sections is None
    assert base.media_url is None
    assert base.is_spoiler is False
    assert base.is_draft is False

    author = ReviewAuthor(id="u", name="User", email="u@example.com")
    assert author.role == "customer"
    assert author.is_verified is False
    assert author.publication is None


# ---------------------------------------------------------------------------
# rate_limit.py — direct helper branches that are not necessarily exercised
# by the endpoint tests above.
# ---------------------------------------------------------------------------


def test_phase4_rate_limit_env_bool_and_rule_matching(monkeypatch):
    import rate_limit as rl

    monkeypatch.delenv("RATE_LIMIT_ENABLED", raising=False)
    assert rl._env_bool("RATE_LIMIT_ENABLED", True) is True
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "YES")
    assert rl._env_bool("RATE_LIMIT_ENABLED", False) is True
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "0")
    assert rl._env_bool("RATE_LIMIT_ENABLED", True) is False

    middleware = rl.RateLimitMiddleware(
        AsyncMock(),
        rules=[rl.Rule("x", "POST", rl.re.compile(r"^/x$"), 1, 60)],
        enabled=True,
    )
    assert middleware._match("POST", "/x").name == "x"
    assert middleware._match("GET", "/x") is None


def test_phase4_rate_limit_client_ip_and_user_key_fallbacks():
    import rate_limit as rl

    middleware = rl.RateLimitMiddleware(AsyncMock(), enabled=True)

    assert middleware._client_ip({"client": ("10.0.0.1", 1234)}, {}) == "10.0.0.1"
    assert middleware._client_ip({}, {}) == "unknown"
    assert (
        middleware._client_ip(
            {"client": ("10.0.0.1", 1234)},
            {b"x-forwarded-for": b"1.1.1.1, 2.2.2.2"},
        )
        == "10.0.0.1"
    )

    trusted = rl.RateLimitMiddleware(AsyncMock(), enabled=True, trust_proxy=True)
    assert (
        trusted._client_ip(
            {"client": ("10.0.0.1", 1234)},
            {b"x-forwarded-for": b"1.1.1.1, 2.2.2.2"},
        )
        == "2.2.2.2"
    )
    assert (
        trusted._client_ip(
            {"client": ("10.0.0.1", 1234)},
            {b"x-forwarded-for": b"   "},
        )
        == "10.0.0.1"
    )

    assert rl.RateLimitMiddleware._user_key({}) is None
    assert rl.RateLimitMiddleware._user_key({b"authorization": b"Basic abc"}) is None
    assert rl.RateLimitMiddleware._user_key({b"authorization": b"Bearer token"}).startswith("u:")


# ---------------------------------------------------------------------------
# profile/support/verification/venue/admin: explicit edge branches that are
# cheap to hit directly in addition to the existing tests.
# ---------------------------------------------------------------------------


def test_phase4_profile_validator_none_branches():
    from routers.profile import ProfileUpdate

    # name=None is intentionally rejected by the production validator.
    with pytest.raises(ValueError, match="Name cannot be empty"):
        ProfileUpdate(name=None)

    # These fields explicitly allow None in the production validators.
    assert ProfileUpdate(phone=None).phone is None
    assert ProfileUpdate(bio=None).bio is None

    # birthdate=None is intentionally rejected by the production validator.
    with pytest.raises(ValueError, match="Birthdate cannot be empty"):
        ProfileUpdate(birthdate=None)


@pytest.mark.asyncio
async def test_phase4_support_uuid_parser_and_missing_request():
    from routers import support as s
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        s._parse_uuid("not-a-uuid")
    assert exc.value.status_code == 404

    conn = AsyncMock()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await s._get_own_request(conn, "not-a-uuid", "u1")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_phase4_support_email_helper_swallows_background_email_failure(monkeypatch):
    from routers import support as s

    sender = AsyncMock(side_effect=RuntimeError("smtp down"))
    monkeypatch.setattr(s, "send_new_ticket_notification", sender)
    await s._email_admin_safely(subject="x")
    sender.assert_awaited_once_with(subject="x")


@pytest.mark.asyncio
async def test_phase4_verification_documents_all_optional_serialization_branches():
    from routers import verification_documents as v
    from models.verification import CaseType, DocumentType

    conn = AsyncMock()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(v, "verify_case_access", AsyncMock(return_value=True))
    try:
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        cid = uuid.uuid4()
        did = uuid.uuid4()
        conn.fetch.return_value = [
            {
                "id": did,
                "case_id": cid,
                "case_type": CaseType.ORGANIZER,
                "doc_type": DocumentType.PAN,
                "version": 1,
                "doc_number_masked": None,
                "issued_by": None,
                "valid_to": None,
                "review_status": "PENDING",
                "reviewer_comment": None,
                "uploaded_by": None,
                "uploaded_at": None,
                "reviewed_by": uuid.uuid4(),
                "reviewed_at": now,
            }
        ]
        result = await v.list_case_documents(cid, current_user={"id": "u1"}, conn=conn)
        assert result[0]["id"] == str(did)
        assert result[0]["case_id"] == str(cid)
        assert result[0]["uploaded_by"] is None
        assert result[0]["uploaded_at"] is None
        assert isinstance(result[0]["reviewed_by"], str)
        assert result[0]["reviewed_at"] == now.isoformat()
    finally:
        monkeypatch.undo()


@pytest.mark.asyncio
async def test_phase4_venue_audit_history_serializes_rows():
    from routers import venue_verification as v

    conn = AsyncMock()
    conn.fetch.return_value = [{"id": uuid.uuid4(), "case_version": 2, "action": "approved"}]
    result = await v.audit_history(uuid.uuid4(), {"id": "admin"}, conn)
    assert result[0]["action"] == "approved"


@pytest.mark.asyncio
async def test_phase4_admin_users_route_delegates_status_without_firebase_uid(monkeypatch):
    from routers import admin_users as r

    conn = AsyncMock()
    background = MagicMock()
    monkeypatch.setattr(r.admin_users, "change_status", AsyncMock(return_value=({"id": "u1"}, None)))

    result = await r.change_status(
        "u1",
        r.StatusChange(status="active", reason="restore"),
        background,
        admin={"id": "admin"},
        conn=conn,
    )

    assert result == {"id": "u1"}
    background.add_task.assert_not_called()


# ---------------------------------------------------------------------------
# Models: notification validator boundary / field defaults
# ---------------------------------------------------------------------------


def test_phase4_notification_event_name_boundaries():
    from models.verification import NotificationCreate
    from pydantic import ValidationError

    uid = uuid.uuid4()
    assert NotificationCreate(user_id=uid, event_name="ab").event_name == "ab"
    with pytest.raises(ValidationError):
        NotificationCreate(user_id=uid, event_name="a")
    with pytest.raises(ValidationError):
        NotificationCreate(user_id=uid, event_name="x" * 101)


# Phase 4 final uncovered-branch tests. These intentionally target the exact
# statements reported by coverage after the preceding suite.


@pytest.mark.asyncio
async def test_phase4_admin_users_router_delegation_paths(monkeypatch):
    from routers import admin_users as router_mod

    async def fake_list_users(*args):
        return {"ok": "list"}

    async def fake_get_user(*args):
        return {"ok": "get"}

    async def fake_change_role(*args):
        return {"ok": "role"}

    monkeypatch.setattr(router_mod.admin_users, "list_users", fake_list_users)
    monkeypatch.setattr(router_mod.admin_users, "get_user", fake_get_user)
    monkeypatch.setattr(router_mod.admin_users, "change_role", fake_change_role)

    assert await router_mod.list_users(None, None, None, 1, 25, None, "conn") == {"ok": "list"}
    assert await router_mod.get_user("u", None, "conn") == {"ok": "get"}
    body = router_mod.RoleChange(role="manager", action="add", reason="test reason")
    assert await router_mod.change_role("u", body, {"id": "a"}, "conn") == {"ok": "role"}


def test_phase4_profile_birthdate_valid_return():
    from routers.profile import ProfileUpdate

    value = date.today().replace(year=date.today().year - 25)
    obj = ProfileUpdate(birthdate=value)
    assert obj.birthdate == value


def test_phase4_support_booking_id_none_and_empty():
    from routers.support import CreateSupportRequest

    base = {"category": "payment", "subject": "Valid subject", "message": "A valid support message"}
    assert CreateSupportRequest(**base, booking_id=None).booking_id is None
    assert CreateSupportRequest(**base, booking_id="").booking_id is None


def test_phase4_venue_validate_decision_invalid():
    from routers.venue_verification import validate_decision
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        validate_decision("not_a_decision", None)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_phase4_venue_submit_missing_case(monkeypatch):
    from routers import venue_verification as v
    from fastapi import HTTPException

    class Tx:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Conn:
        def transaction(self):
            return Tx()

        async def fetchrow(self, *args):
            return None

    with pytest.raises(HTTPException) as exc:
        await v.submit_application("case", {"id": "user"}, Conn())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_phase4_venue_upload_missing_case_and_invalid_status(monkeypatch):
    from routers import venue_verification as v
    from fastapi import HTTPException

    class Conn:
        def __init__(self, row):
            self.row = row

        async def fetchrow(self, *args):
            return self.row

    file_obj = type("F", (), {"content_type": "image/jpeg"})()
    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document("case", "venue_photo", file_obj, {"id": "u"}, Conn(None))
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document(
            "case", "venue_photo", file_obj, {"id": "u"}, Conn({"id": "c", "status": "submitted"})
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_phase4_venue_download_missing_document(monkeypatch):
    from routers import venue_verification as v
    from fastapi import HTTPException

    async def allow_access(*args):
        return None

    monkeypatch.setattr(v, "_check_case_access", allow_access)

    class Conn:
        async def fetchrow(self, *args):
            return None

    with pytest.raises(HTTPException) as exc:
        await v.download_case_document("case", "doc", {"id": "u"}, Conn())
    assert exc.value.status_code == 404


def test_phase4_verification_legal_name_blank():
    from models.verification import OrganizerProfileCreate, BusinessType

    with pytest.raises(ValueError, match="legal_name cannot be blank"):
        OrganizerProfileCreate(legal_name="   ", business_type=BusinessType.COMPANY)


def test_phase4_rate_limit_sweep_stale_entry():
    import rate_limit

    limiter = rate_limit.RateLimiter()
    limiter._hits = {"stale": [0.0], "empty": []}
    limiter._last_sweep = 0.0
    limiter._sweep(rate_limit.MAX_WINDOW + 61)
    assert "stale" not in limiter._hits
    assert "empty" not in limiter._hits


@pytest.mark.asyncio
async def test_phase4_rate_limit_noop_receive():
    import rate_limit

    result = await rate_limit._noop_receive()
    assert result == {"type": "http.request", "body": b"", "more_body": False}


# ---------------------------------------------------------------------------
# Final Phase 4 coverage cleanup
# ---------------------------------------------------------------------------


def test_phase4_verification_legal_name_whitespace_is_stripped():
    from models.verification import OrganizerProfileCreate, BusinessType

    obj = OrganizerProfileCreate(
        legal_name="   Valid Legal Name   ",
        business_type=BusinessType.COMPANY,
    )
    assert obj.legal_name == "Valid Legal Name"


def test_phase4_support_strip_text_rejects_whitespace():
    from routers.support import CreateSupportRequest

    with pytest.raises(ValueError, match="cannot be empty"):
        CreateSupportRequest(
            category="payment",
            subject="     ",
            message="A valid support message",
        )


@pytest.mark.asyncio
async def test_phase4_venue_case_access_fetches_and_rejects_non_applicant():
    from routers import venue_verification as v
    from fastapi import HTTPException

    class Conn:
        async def fetchrow(self, *args):
            return {"applicant_id": "different-user"}

    with pytest.raises(HTTPException) as exc:
        await v._check_case_access(Conn(), "case-id", {"id": "requesting-user", "roles": []})
    assert exc.value.status_code == 404


@pytest.mark.parametrize("decision", ["rejected", "changes_requested"])
def test_phase4_venue_validate_decision_requires_reason(decision):
    from routers.venue_verification import validate_decision
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        validate_decision(decision, "   ")
    assert exc.value.status_code == 422
    assert "reason is required" in exc.value.detail
