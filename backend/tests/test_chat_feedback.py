import pytest
import asyncpg
from fastapi import HTTPException

from routers import chat


class FakeConn:
    def __init__(self, error=None):
        self.error = error
        self.execute_calls = []

    async def execute(self, query, *args):
        self.execute_calls.append((query, args))

        if self.error:
            raise self.error

        return "INSERT 0 1"


class FakePool:
    """Fake asyncpg pool that returns a FakeConn from acquire()."""

    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeResolved:
    """Small awaitable wrapper used to mock async get_pool()."""

    def __init__(self, value):
        self.value = value

    def __await__(self):
        async def _resolve():
            return self.value

        return _resolve().__await__()


def _resolved(value):
    return FakeResolved(value)


@pytest.mark.asyncio
async def test_feedback_accepts_positive_rating(monkeypatch):
    conn = FakeConn()

    monkeypatch.setattr(
        chat,
        "get_pool",
        lambda: _resolved(FakePool(conn)),
    )

    monkeypatch.setattr(
        chat,
        "get_optional_user",
        lambda auth, conn: _resolved(
            {"id": "user-1", "status": "active"}
        ),
    )

    body = chat.ChatFeedbackRequest(
        reply_id="123e4567-e89b-12d3-a456-426614174000",
        rating=1,
    )

    result = await chat.chat_feedback(body, None)

    assert result["ok"] is True
    assert len(conn.execute_calls) == 1

    query, args = conn.execute_calls[0]

    assert "chat_feedback" in query
    assert str(args[0]) == "123e4567-e89b-12d3-a456-426614174000"
    assert args[1] == "user-1"
    assert args[2] == 1


@pytest.mark.asyncio
async def test_feedback_from_a_guest_is_refused(monkeypatch):
    conn = FakeConn()

    monkeypatch.setattr(
        chat,
        "get_pool",
        lambda: _resolved(FakePool(conn)),
    )

    monkeypatch.setattr(
        chat,
        "get_optional_user",
        lambda auth, conn: _resolved(None),
    )

    body = chat.ChatFeedbackRequest(
        reply_id="123e4567-e89b-12d3-a456-426614174001",
        rating=-1,
    )

    with pytest.raises(HTTPException) as err:
        await chat.chat_feedback(body, None)

    assert err.value.status_code == 401
    assert conn.execute_calls == []


@pytest.mark.asyncio
async def test_feedback_rejects_duplicate_reply(monkeypatch):
    conn = FakeConn(
        error=asyncpg.UniqueViolationError("duplicate")
    )

    monkeypatch.setattr(
        chat,
        "get_pool",
        lambda: _resolved(FakePool(conn)),
    )

    monkeypatch.setattr(
        chat,
        "get_optional_user",
        lambda auth, conn: _resolved({"id": "user-1", "status": "active"}),
    )

    body = chat.ChatFeedbackRequest(
        reply_id="123e4567-e89b-12d3-a456-426614174002",
        rating=1,
    )

    with pytest.raises(HTTPException) as exc:
        await chat.chat_feedback(body, None)

    assert exc.value.status_code == 409


def test_feedback_rejects_invalid_rating():
    with pytest.raises(Exception):
        chat.ChatFeedbackRequest(
            reply_id="123e4567-e89b-12d3-a456-426614174003",
            rating=0,
        )


def test_feedback_rejects_invalid_reply_id():
    with pytest.raises(Exception):
        chat.ChatFeedbackRequest(
            reply_id="not-a-valid-uuid",
            rating=1,
        )


@pytest.mark.asyncio
async def test_chat_endpoints_admin_logs_and_stream(monkeypatch):
    from unittest.mock import AsyncMock
    import config
    from services import chatbot

    assert chat._is_admin(None) is False
    assert chat._is_admin({"role": "ADMIN"}) is True
    assert chat._is_admin({"role": "customer", "roles": ["admin"]}) is True
    assert chat._is_admin({"role": "customer", "roles": "Admin"}) is True
    assert chat._is_admin({"role": "customer", "roles": ["customer"]}) is False

    # Chat disabled -> 503
    monkeypatch.setattr(config, "CHAT_ENABLED", False)
    with pytest.raises(HTTPException) as exc_off:
        await chat.chat(chat.ChatRequest(message="hi"), None)
    assert exc_off.value.status_code == 503

    monkeypatch.setattr(config, "CHAT_ENABLED", True)
    conn = FakeConn()
    conn.fetch = AsyncMock(return_value=[{"id": "1", "provider": "openai", "model": "gpt"}])
    monkeypatch.setattr(chat, "get_pool", lambda: _resolved(FakePool(conn)))
    monkeypatch.setattr(chat, "get_optional_user", lambda auth, c: _resolved({"id": "u1", "status": "suspended", "role": "admin"}))

    # Suspended user loses admin access on /logs -> 403
    with pytest.raises(HTTPException) as exc_adm:
        await chat.chat_logs(chat.ChatLogQuery(), None)
    assert exc_adm.value.status_code == 403

    # Active admin sees filtered logs
    monkeypatch.setattr(chat, "get_optional_user", lambda auth, c: _resolved({"id": "u1", "status": "active", "role": "admin"}))
    logs = await chat.chat_logs(chat.ChatLogQuery(provider="openai", model="gpt", limit=5), None)
    assert len(logs["logs"]) == 1
    sql_logs, *args_logs = conn.fetch.await_args.args
    assert "provider = $1 AND model = $2" in sql_logs and args_logs == ["openai", "gpt", 5]

    # /chat handles busy / unavailable
    monkeypatch.setattr(chatbot, "answer", AsyncMock(side_effect=chatbot.AssistantUnavailable("busy", busy=True)))
    with pytest.raises(HTTPException) as exc_busy:
        await chat.chat(chat.ChatRequest(message="hi"), None)
    assert exc_busy.value.status_code == 503 and exc_busy.value.detail == chatbot.BUSY_REPLY

    monkeypatch.setattr(chatbot, "answer", AsyncMock(return_value="Hello!"))
    assert await chat.chat(chat.ChatRequest(message="hi"), None) == {"reply": "Hello!"}

    # /stream 503 before SSE and SSE frames when ready
    monkeypatch.setattr(chatbot, "_get_client", lambda: (_ for _ in ()).throw(chatbot.AssistantUnavailable("down")))
    with pytest.raises(HTTPException) as exc_st:
        await chat.chat_stream(chat.ChatRequest(message="hi"), None)
    assert exc_st.value.status_code == 503

    monkeypatch.setattr(chatbot, "_get_client", lambda: object())

    async def fake_stream(*args):
        yield {"type": "text", "text": "Hi"}

    monkeypatch.setattr(chatbot, "answer_stream", fake_stream)
    resp = await chat.chat_stream(chat.ChatRequest(message="hi"), None)
    chunks = [c async for c in resp.body_iterator]
    assert chunks == ['data: {"type": "text", "text": "Hi"}\n\n']
    assert resp.headers["Cache-Control"] == "no-cache"