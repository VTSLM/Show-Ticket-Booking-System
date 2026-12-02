"""Additional coverage tests for services.chatbot.

These tests intentionally exercise the branches that are easy to miss in the
main chatbot test suite. They mock model/database/tool boundaries and do not
modify production code.
"""

import asyncio
import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import chatbot


# ---------------------------------------------------------------------------
# Small test helpers
# ---------------------------------------------------------------------------

class AsyncAcquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class Pool:
    def __init__(self, conn=None):
        self.conn = conn or MagicMock()

    def acquire(self):
        return AsyncAcquire(self.conn)


def resp(output=None, text="", rid="resp-test", usage=None):
    return SimpleNamespace(
        id=rid,
        output=output or [],
        output_text=text,
        usage=usage,
    )


def call(name, arguments=None, call_id="call-test"):
    return SimpleNamespace(
        type="function_call",
        name=name,
        arguments=json.dumps(arguments or {}),
        call_id=call_id,
    )


async def collect(aiter):
    return [item async for item in aiter]


def response_stream(*events):
    async def gen():
        for event in events:
            yield event
    return gen()


@pytest.fixture(autouse=True)
def clean_chat_env(monkeypatch):
    for key in (
        "CHAT_PROVIDER",
        "CHAT_MODEL",
        "CHAT_BASE_URL",
        "CHAT_TIMEOUT_SECONDS",
        "CHAT_REASONING_EFFORT",
        "CHAT_MAX_TOKENS",
        "CHAT_PRICING_JSON",
        "OPENAI_CHAT_MODEL",
        "OPENAI_REVIEW_MODEL",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setattr(chatbot, "_clients", {})


# ---------------------------------------------------------------------------
# Configuration / metrics / utility branches
# ---------------------------------------------------------------------------

def test_max_tokens_invalid_value_uses_default(monkeypatch):
    monkeypatch.setenv("CHAT_MAX_TOKENS", "not-an-int")
    assert chatbot._max_tokens() == chatbot.CHAT_API_MAX_TOKENS


def test_timeout_invalid_value_uses_fallback(monkeypatch):
    monkeypatch.setenv("CHAT_TIMEOUT_SECONDS", "not-a-float")
    assert chatbot._timeout("openai") == 25.0


@pytest.mark.parametrize(
    "provider,expected",
    [
        ("gemini", "minimal"),
        ("ollama", None),
        ("groq", None),
    ],
)
def test_reasoning_effort_uses_provider_default(monkeypatch, provider, expected):
    monkeypatch.setenv("CHAT_PROVIDER", provider)
    assert chatbot._reasoning_effort(provider) == expected


def test_reasoning_effort_strips_value_and_empty_becomes_none(monkeypatch):
    monkeypatch.setenv("CHAT_REASONING_EFFORT", "  high  ")
    assert chatbot._reasoning_effort("openai") == "high"

    monkeypatch.setenv("CHAT_REASONING_EFFORT", "   ")
    assert chatbot._reasoning_effort("openai") is None


@pytest.mark.parametrize(
    "value,expected",
    [
        (" OPENAI ", "openai"),
        ("gemini", "gemini"),
        ("ollama", "ollama"),
        ("groq", "groq"),
        ("unknown-provider", "openai"),
        ("", "openai"),
    ],
)
def test_provider_selection(value, expected, monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", value)
    assert chatbot._provider() == expected


def test_model_openai_precedence(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "openai")
    monkeypatch.setenv("CHAT_MODEL", " custom-model ")
    assert chatbot._model() == "custom-model"

    monkeypatch.delenv("CHAT_MODEL")
    monkeypatch.setenv("OPENAI_CHAT_MODEL", "chat-model")
    monkeypatch.setenv("OPENAI_REVIEW_MODEL", "review-model")
    assert chatbot._model() == "chat-model"

    monkeypatch.delenv("OPENAI_CHAT_MODEL")
    assert chatbot._model() == "review-model"

    monkeypatch.delenv("OPENAI_REVIEW_MODEL")
    assert chatbot._model() == "gpt-6-luna"


@pytest.mark.parametrize(
    "provider,expected",
    [
        ("gemini", "gemini-3.8-flash"),
        ("ollama", "llama3.1"),
        ("groq", "openai/gpt-oss-120b"),
    ],
)
def test_model_provider_defaults(provider, expected, monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", provider)
    assert chatbot._model() == expected


def test_get_client_missing_required_key(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(chatbot.AssistantUnavailable, match="OPENAI_API_KEY"):
        chatbot._get_client()


@pytest.mark.parametrize("provider", ["ollama"])
def test_get_client_local_provider_uses_local_key(monkeypatch, provider):
    monkeypatch.setenv("CHAT_PROVIDER", provider)

    fake = MagicMock(name="AsyncOpenAI")
    monkeypatch.setattr(chatbot, "AsyncOpenAI", fake)

    client1 = chatbot._get_client()
    client2 = chatbot._get_client()

    assert client1 is client2
    fake.assert_called_once()
    kwargs = fake.call_args.kwargs
    assert kwargs["api_key"] == "local"
    assert kwargs["base_url"] == chatbot.PROVIDERS[provider]["base_url"]


def test_get_client_respects_custom_base_url(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    monkeypatch.setenv("CHAT_BASE_URL", "http://custom/v1")

    fake = MagicMock()
    monkeypatch.setattr(chatbot, "AsyncOpenAI", fake)

    chatbot._get_client()

    assert fake.call_args.kwargs["base_url"] == "http://custom/v1"


def test_chat_tools_only_contains_supported_schema_fields(monkeypatch):
    monkeypatch.setattr(
        chatbot,
        "TOOL_SCHEMAS",
        [
            {
                "name": "x",
                "description": "desc",
                "parameters": {
                    "properties": {"a": {"type": "string"}},
                    "required": ["a"],
                    "additionalProperties": False,
                },
                "extra": "ignored",
            },
            {
                "name": "y",
                "description": "desc2",
                "parameters": {
                    "properties": {},
                    "required": [],
                },
            },
        ],
    )

    tools = chatbot._chat_tools()

    assert tools[0]["function"] == {
        "name": "x",
        "description": "desc",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "string"}},
        },
    }
    assert "parameters" not in tools[1]["function"]


def test_prepare_preserves_history_and_adds_user_message():
    instructions, items = chatbot._prepare(
        "hello",
        [
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "reply"},
        ],
        {
            "event_id": "event-1",
            "show_id": "show-1",
            "booking_id": "booking-1",
        },
        {"name": "Asha Patel"},
    )

    assert items == [
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "hello"},
    ]
    assert "Asha" in instructions
    assert "event-1" in instructions
    assert "show-1" in instructions
    assert "booking-1" in instructions


def test_prepare_guest_without_context():
    instructions, items = chatbot._prepare(
        "hi",
        [],
        {},
        None,
    )
    assert "NOT logged in" in instructions
    assert items == [{"role": "user", "content": "hi"}]


def test_pricing_invalid_json_returns_empty_dict(monkeypatch):
    monkeypatch.setenv("CHAT_PRICING_JSON", "{bad-json")
    assert chatbot._pricing() == {}


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('{"openai": {"gpt-x": {"input_per_1m": 1, "output_per_1m": 2}}}', True),
        ('[]', False),
        ('"hello"', False),
        ("null", False),
    ],
)
def test_pricing_accepts_only_dict(raw, expected, monkeypatch):
    monkeypatch.setenv("CHAT_PRICING_JSON", raw)
    result = chatbot._pricing()
    assert (isinstance(result, dict) and result != {}) is expected


@pytest.mark.parametrize(
    "input_tokens,output_tokens,expected",
    [
        (None, 10, None),
        (10, None, None),
        (10, 20, 0.00005),
    ],
)
def test_estimate_cost_missing_or_valid_tokens(
    input_tokens,
    output_tokens,
    expected,
    monkeypatch,
):
    monkeypatch.setenv(
        "CHAT_PRICING_JSON",
        json.dumps(
            {
                "openai": {
                    "gpt-x": {
                        "input_per_1m": 1,
                        "output_per_1m": 2,
                    }
                }
            }
        ),
    )
    monkeypatch.setenv("CHAT_MODEL", "gpt-x")

    assert (
        chatbot._estimate_cost(
            "openai",
            "gpt-x",
            input_tokens,
            output_tokens,
        )
        == expected
    )


@pytest.mark.parametrize(
    "pricing",
    [
        {"openai": "not-a-dict"},
        {"openai": {"gpt-x": "not-a-dict"}},
        {"openai": {"gpt-x": {"input_per_1m": "bad", "output_per_1m": 2}}},
    ],
)
def test_estimate_cost_rejects_bad_pricing(pricing, monkeypatch):
    monkeypatch.setenv("CHAT_PRICING_JSON", json.dumps(pricing))
    assert chatbot._estimate_cost("openai", "gpt-x", 10, 20) is None


def test_estimate_cost_uses_wildcard_pricing(monkeypatch):
    monkeypatch.setenv(
        "CHAT_PRICING_JSON",
        json.dumps(
            {
                "openai": {
                    "*": {
                        "input_per_1m": 1,
                        "output_per_1m": 3,
                    }
                }
            }
        ),
    )

    assert chatbot._estimate_cost("openai", "unknown", 1000, 1000) == 0.004


def test_record_usage_supports_prompt_completion_tokens(monkeypatch):
    monkeypatch.setenv(
        "CHAT_PRICING_JSON",
        json.dumps(
            {
                "openai": {
                    "gpt-6-luna": {
                        "input_per_1m": 1,
                        "output_per_1m": 2,
                    }
                }
            }
        ),
    )

    metrics = chatbot._new_metrics("reply-1")
    usage = SimpleNamespace(
        prompt_tokens=100,
        completion_tokens=50,
        total_tokens=150,
    )

    chatbot._record_usage(metrics, usage)

    assert metrics["input_tokens"] == 100
    assert metrics["output_tokens"] == 50
    assert metrics["total_tokens"] == 150
    assert metrics["estimated_cost_usd"] == 0.0002


def test_record_usage_ignores_none():
    metrics = chatbot._new_metrics("reply-1")
    before = dict(metrics)

    chatbot._record_usage(metrics, None)

    assert metrics == before


def test_record_usage_handles_broken_usage_object(monkeypatch):
    metrics = chatbot._new_metrics("reply-1")

    class Broken:
        def __getattribute__(self, name):
            if name in {
                "input_tokens",
                "prompt_tokens",
                "output_tokens",
                "completion_tokens",
                "total_tokens",
            }:
                raise RuntimeError("broken usage")
            return object.__getattribute__(self, name)

    # The production function deliberately swallows extraction failures.
    chatbot._record_usage(metrics, Broken())
    assert metrics["input_tokens"] is None


def test_finish_metrics_without_first_text(monkeypatch):
    metrics = chatbot._new_metrics("reply-1")
    monkeypatch.setattr(chatbot.time, "perf_counter", lambda: metrics["started_at"] + 0.123)

    chatbot._finish_metrics(metrics)

    assert metrics["ttft_ms"] is None
    assert metrics["total_time_ms"] == 123


def test_finish_metrics_with_first_text(monkeypatch):
    metrics = chatbot._new_metrics("reply-1")
    metrics["first_text_at"] = metrics["started_at"] + 0.045
    monkeypatch.setattr(chatbot.time, "perf_counter", lambda: metrics["started_at"] + 0.123)

    chatbot._finish_metrics(metrics)

    assert metrics["ttft_ms"] == 45
    assert metrics["total_time_ms"] == 123


# ---------------------------------------------------------------------------
# Reply logging
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_write_reply_log_awaits_async_execute(monkeypatch):
    conn = MagicMock()
    conn.execute = AsyncMock(return_value="OK")

    pool = Pool(conn)

    async def get_pool():
        return pool

    monkeypatch.setattr(chatbot, "_new_metrics", chatbot._new_metrics)
    monkeypatch.setattr("database.get_pool", get_pool)

    metrics = chatbot._new_metrics("reply-123")
    metrics["tools_used"] = ["search_shows"]

    await chatbot._write_reply_log(metrics)

    conn.execute.assert_awaited_once()
    args = conn.execute.await_args.args
    assert args[1] == "reply-123"
    assert args[2] == metrics["provider"]
    assert json.loads(args[4]) == ["search_shows"]


@pytest.mark.asyncio
async def test_write_reply_log_handles_sync_execute(monkeypatch):
    conn = MagicMock()
    conn.execute = MagicMock(return_value="OK")
    pool = Pool(conn)

    async def get_pool():
        return pool

    monkeypatch.setattr("database.get_pool", get_pool)

    await chatbot._write_reply_log(chatbot._new_metrics("reply-sync"))

    conn.execute.assert_called_once()


@pytest.mark.asyncio
async def test_write_reply_log_swallows_pool_error(monkeypatch):
    async def get_pool():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("database.get_pool", get_pool)

    # Best-effort logging must never raise.
    await chatbot._write_reply_log(chatbot._new_metrics("reply-error"))


def test_schedule_reply_log_with_no_running_loop(monkeypatch):
    monkeypatch.setattr(
        chatbot.asyncio,
        "create_task",
        MagicMock(side_effect=RuntimeError("no loop")),
    )

    chatbot._schedule_reply_log(chatbot._new_metrics("reply-no-loop"))


@pytest.mark.asyncio
async def test_schedule_reply_log_creates_task(monkeypatch):
    task = MagicMock()
    create_task = MagicMock(return_value=task)

    monkeypatch.setattr(chatbot.asyncio, "create_task", create_task)

    metrics = chatbot._new_metrics("reply-task")
    chatbot._schedule_reply_log(metrics)

    create_task.assert_called_once()


# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_calls_success_and_serializes_result(monkeypatch):
    seen = {}

    async def fake_run_tool(name, arguments, conn, user):
        seen["name"] = name
        seen["arguments"] = arguments
        seen["user"] = user
        return {"ok": True, "value": 123}

    monkeypatch.setattr(chatbot, "run_tool", fake_run_tool)

    call1 = call("search_shows", {"query": "Dune"}, "c1")
    result = await chatbot._run_calls(
        [call1],
        Pool(),
        {"id": "u1"},
    )

    assert seen["name"] == "search_shows"
    assert json.loads(seen["arguments"]) == {"query": "Dune"}
    assert result == [
        {
            "type": "function_call_output",
            "call_id": "c1",
            "output": '{"ok": true, "value": 123}',
        }
    ]


@pytest.mark.asyncio
async def test_run_calls_converts_tool_exception_to_tool_failed(monkeypatch):
    async def boom(*args):
        raise RuntimeError("tool exploded")

    monkeypatch.setattr(chatbot, "run_tool", boom)

    result = await chatbot._run_calls(
        [call("search_shows", {})],
        Pool(),
        None,
    )

    assert json.loads(result[0]["output"]) == {"error": "tool_failed"}


# ---------------------------------------------------------------------------
# Simple lookup replies: all branches
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "tool_name,result",
    [
        ("other", {"bookings": []}),
        ("get_my_bookings", {"error": "tool_failed"}),
        ("get_my_bookings", {"bookings": "not-a-list"}),
        ("get_my_wishlist", {"items": "not-a-list"}),
    ],
)
def test_simple_lookup_returns_none_for_non_renderable_results(tool_name, result):
    assert chatbot._simple_lookup_reply("x", tool_name, result) is None


@pytest.mark.parametrize(
    "result,expected",
    [
        (
            {"error": "not_found", "message": "Booking was not found."},
            "Booking was not found.",
        ),
        (
            {"error": "not_found"},
            "I couldn't find that booking.",
        ),
    ],
)
def test_simple_lookup_not_found(result, expected):
    assert (
        chatbot._simple_lookup_reply(
            "booking",
            "get_booking_status",
            result,
        )
        == expected
    )


@pytest.mark.parametrize(
    "which,expected",
    [
        ("past", "You don't have any past bookings."),
        ("all", "You don't have any bookings yet."),
        ("upcoming", "You don't have any upcoming bookings."),
        ("future", "You don't have any upcoming bookings."),
    ],
)
def test_simple_lookup_empty_bookings_variants(which, expected):
    assert (
        chatbot._simple_lookup_reply(
            "bookings",
            "get_my_bookings",
            {"which": which, "bookings": []},
        )
        == expected
    )


def test_simple_lookup_all_booking_fields_and_more_than_ten():
    bookings = [
        {
            "event": "Event 1",
            "show_time": "7 PM",
            "venue": "PVR",
            "status": "confirmed",
            "payment_status": "paid",
            "link": "/bookings/1",
        }
    ] + [{} for _ in range(10)]

    reply = chatbot._simple_lookup_reply(
        "my bookings",
        "get_my_bookings",
        {
            "which": "all",
            "bookings": bookings,
        },
    )

    assert "Here are your bookings:" in reply
    assert "Event 1" in reply
    assert "payment: paid" in reply
    assert "/bookings/1" in reply
    assert "[View all bookings](/bookings)" in reply
    assert "Your show" in reply
    assert "time unavailable" in reply
    assert "venue unavailable" in reply


def test_simple_lookup_booking_status_all_optional_branches():
    reply = chatbot._simple_lookup_reply(
        "status",
        "get_booking_status",
        {
            "event": "Dune",
            "status": "confirmed",
            "payment_status": "successful",
            "seats": "A1, A2",
            "show_time": "7 PM",
            "venue": "PVR",
            "can_cancel_now": True,
            "cancel_before": "6 PM",
            "link": "/bookings/dune",
        },
    )

    assert "Dune" in reply
    assert "Payment: successful." in reply
    assert "Seats: A1, A2." in reply
    assert "Show: 7 PM at PVR." in reply
    assert "You can cancel it until 6 PM." in reply
    assert "/bookings/dune" in reply

    cutoff = chatbot._simple_lookup_reply(
        "status",
        "get_booking_status",
        {
            "can_cancel_now": False,
            "cancel_before": "5 PM",
        },
    )

    assert "The cancellation cutoff was 5 PM." in cutoff


def test_simple_lookup_wishlist_empty_and_items():
    assert (
        chatbot._simple_lookup_reply(
            "wishlist",
            "get_my_wishlist",
            {"items": []},
        )
        == "Your wishlist is empty. [Open wishlist](/wishlist)"
    )

    reply = chatbot._simple_lookup_reply(
        "wishlist",
        "get_my_wishlist",
        {
            "items": [
                {"title": "Dune", "next_show": "Friday", "link": "/events/1"},
                {"title": None, "next_show": None},
            ]
        },
    )

    assert "• **Dune** — next show: Friday · [View](/events/1)" in reply
    assert "Untitled event" in reply
    assert "/wishlist" in reply


# ---------------------------------------------------------------------------
# Show-card replies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "tool_name,result",
    [
        ("other", {}),
        ("search_shows", "not-a-dict"),
        ("search_shows", {"error": "tool_failed"}),
        ("search_shows", {"error": "login_required"}),
        ("recommend_events", {}),
        ("get_event_details", {}),
        ("search_shows", {}),
    ],
)
def test_show_result_reply_guard_branches(tool_name, result):
    result_text = chatbot._show_result_reply(tool_name, result)

    if tool_name == "search_shows" and isinstance(result, dict) and result.get("error") == "login_required":
        assert result_text == "Please [log in](/auth/login) to get personalized results."
    else:
        assert result_text is None


@pytest.mark.parametrize(
    "tool_name,result,expected",
    [
        ("recommend_events", {"events": []}, "Here are some recommendations for you:"),
        (
            "get_event_details",
            {"upcoming_shows": []},
            "Here are the upcoming shows:",
        ),
        (
            "search_shows",
            {"total_events": 0, "events": []},
            "I couldn't find any matching shows.",
        ),
        (
            "search_shows",
            {"total_events": 2, "events": [{"title": "Dune"}]},
            "Here are the shows I found:",
        ),
    ],
)
def test_show_result_reply_success_variants(tool_name, result, expected):
    assert chatbot._show_result_reply(tool_name, result) == expected


def test_function_calls_filters_non_function_outputs():
    response = SimpleNamespace(
        output=[
            SimpleNamespace(type="message"),
            SimpleNamespace(type="function_call", name="search_shows"),
            SimpleNamespace(type="other"),
        ]
    )

    calls = chatbot._function_calls(response)

    assert len(calls) == 1
    assert calls[0].name == "search_shows"


# ---------------------------------------------------------------------------
# OpenAI non-streaming answer branches
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_answer_returns_fallback_when_model_only_returns_function_call(
    monkeypatch,
):
    client = MagicMock()
    client.responses.create = AsyncMock(
        return_value=resp(
            [call("search_shows", {"query": "Dune"})],
            rid="r1",
        )
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(return_value=[
            {
                "type": "function_call_output",
                "call_id": "c",
                "output": json.dumps({"events": []}),
            }
        ]),
    )
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    reply = await chatbot.answer("Dune", [], {}, None, Pool())

    assert reply == chatbot.FALLBACK_REPLY


@pytest.mark.asyncio
async def test_answer_returns_empty_output_fallback(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(return_value=resp([], text="   "))

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    assert (
        await chatbot.answer("hi", [], {}, None, Pool())
        == chatbot.FALLBACK_REPLY
    )


@pytest.mark.asyncio
async def test_answer_reruns_model_after_non_personal_tool(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(
        side_effect=[
            resp(
                [call("search_shows", {"query": "Dune"})],
                rid="r1",
            ),
            resp([], text="Here are the shows."),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    reply = await chatbot.answer("Dune", [], {}, None, Pool())

    assert reply == "Here are the shows."
    assert client.responses.create.await_count == 2
    second = client.responses.create.await_args_list[1].kwargs
    assert second["previous_response_id"] == "r1"


@pytest.mark.asyncio
async def test_answer_handles_bad_simple_lookup_output(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(
        side_effect=[
            resp([call("get_my_bookings", {})], rid="r1"),
            resp([], text="Fallback model response"),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": "{not-json",
                }
            ]
        ),
    )
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    assert (
        await chatbot.answer("bookings", [], {}, None, Pool())
        == "Fallback model response"
    )


@pytest.mark.asyncio
async def test_answer_preserves_assistant_unavailable(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(
        side_effect=chatbot.AssistantUnavailable("already unavailable")
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    with pytest.raises(chatbot.AssistantUnavailable, match="already unavailable"):
        await chatbot.answer("hi", [], {}, None, Pool())


# ---------------------------------------------------------------------------
# OpenAI streaming answer branches
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_answer_stream_text_and_incomplete(monkeypatch):
    client = MagicMock()

    final = resp([], usage=SimpleNamespace(
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
    ))

    events = [
        SimpleNamespace(
            type="response.output_text.delta",
            delta="hello",
        ),
        SimpleNamespace(
            type="response.incomplete",
            response=final,
        ),
    ]

    client.responses.create = AsyncMock(
        return_value=response_stream(*events)
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot.answer_stream(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert result[0] == {"type": "delta", "text": "hello"}
    assert result[-1]["type"] == "done"
    assert result[-1]["truncated"] is True


@pytest.mark.asyncio
async def test_answer_stream_ignores_empty_delta_and_handles_failed_event(
    monkeypatch,
):
    client = MagicMock()

    client.responses.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(type="response.output_text.delta", delta=""),
            SimpleNamespace(type="response.failed"),
        )
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot.answer_stream(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert result == [
        {
            "type": "error",
            "message": chatbot.ERROR_REPLY,
            "reason": "failed",
        }
    ]


@pytest.mark.asyncio
async def test_answer_stream_tool_status_unknown_tool_and_cards(monkeypatch):
    client = MagicMock()

    final1 = resp(
        [call("search_shows", {"query": "Dune"}, "c1")],
        rid="r1",
    )
    final2 = resp([], text="unused", rid="r2")

    client.responses.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    type="response.completed",
                    response=final1,
                )
            ),
            response_stream(
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta="Done",
                ),
                SimpleNamespace(
                    type="response.completed",
                    response=final2,
                ),
            ),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    outputs = [
        {
            "type": "function_call_output",
            "call_id": "c1",
            "output": json.dumps(
                {
                    "events": [
                        {
                            "shows": [
                                {"show_id": "s1", "title": "Dune"},
                                {"title": "missing id"},
                                "not-a-dict",
                            ]
                        }
                    ],
                    "upcoming_shows": [
                        {"show_id": "s2", "title": "Concert"},
                        {"title": "missing id"},
                    ],
                }
            ),
        }
    ]

    monkeypatch.setattr(chatbot, "_run_calls", AsyncMock(return_value=outputs))

    result = await collect(
        chatbot.answer_stream(
            "Dune",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert any(e["type"] == "status" for e in result)
    cards = next(e for e in result if e["type"] == "cards")
    assert [c["show_id"] for c in cards["cards"]] == ["s1", "s2"]
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_answer_stream_skips_malformed_tool_output(monkeypatch):
    client = MagicMock()

    client.responses.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    type="response.completed",
                    response=resp(
                        [call("search_shows", {})],
                        rid="r1",
                    ),
                )
            ),
            response_stream(
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta="continued",
                ),
                SimpleNamespace(
                    type="response.completed",
                    response=resp([], rid="r2"),
                ),
            ),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": "{broken-json",
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "search",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {"type": "delta", "text": "continued"} in result


@pytest.mark.asyncio
async def test_answer_stream_show_tool_round_then_model_reply(monkeypatch):
    client = MagicMock()

    client.responses.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    type="response.completed",
                    response=resp(
                        [call("search_shows", {})],
                        rid="r1",
                    ),
                )
            ),
            response_stream(
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta="Here are the shows I found:",
                ),
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta=" Enjoy!",
                ),
                SimpleNamespace(
                    type="response.completed",
                    response=resp([], rid="r2"),
                ),
            ),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps(
                        {
                            "total_events": 1,
                            "events": [{"title": "Dune"}],
                        }
                    ),
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "Dune",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {"type": "status", "tool": "search_shows", "text": "Searching shows…"} in result
    assert {"type": "delta", "text": "Here are the shows I found:"} in result
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_answer_stream_direct_show_reply_handles_bad_json(monkeypatch):
    client = MagicMock()

    client.responses.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    type="response.completed",
                    response=resp(
                        [call("search_shows", {})],
                        rid="r1",
                    ),
                )
            ),
            response_stream(
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta="model reply",
                ),
                SimpleNamespace(
                    type="response.completed",
                    response=resp([], rid="r2"),
                ),
            ),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": "{bad-json",
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "Dune",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {"type": "delta", "text": "model reply"} in result


@pytest.mark.asyncio
async def test_answer_stream_simple_lookup_direct_reply(monkeypatch):
    client = MagicMock()

    client.responses.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(
                type="response.completed",
                response=resp(
                    [call("get_my_bookings", {"which": "upcoming"})],
                    rid="r1",
                ),
            )
        )
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps(
                        {
                            "bookings": [],
                            "which": "upcoming",
                        }
                    ),
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "my bookings",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {
        "type": "delta",
        "text": "You don't have any upcoming bookings.",
    } in result
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_answer_stream_simple_lookup_bad_json_continues(monkeypatch):
    client = MagicMock()

    client.responses.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    type="response.completed",
                    response=resp(
                        [call("get_my_bookings", {})],
                        rid="r1",
                    ),
                )
            ),
            response_stream(
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta="fallback",
                ),
                SimpleNamespace(
                    type="response.completed",
                    response=resp([], rid="r2"),
                ),
            ),
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": "{bad-json",
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "bookings",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {"type": "delta", "text": "fallback"} in result


@pytest.mark.asyncio
async def test_answer_stream_max_tool_rounds_fallback(monkeypatch):
    client = MagicMock()

    # Every response asks for another tool call. The MAX_TOOL_ROUNDS+1
    # response is never needed because the fallback is emitted at the limit.
    client.responses.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    type="response.completed",
                    response=resp(
                        [call("search_shows", {})],
                        rid=f"r{i}",
                    ),
                )
            )
            for i in range(chatbot.MAX_TOOL_ROUNDS + 1)
        ]
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "search",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {
        "type": "delta",
        "text": chatbot.FALLBACK_REPLY,
    } in result


# ---------------------------------------------------------------------------
# Gemini / Ollama chat-completions branches
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_stream_usage_only_chunk_is_recorded(monkeypatch):
    client = MagicMock()

    usage = SimpleNamespace(
        input_tokens=20,
        output_tokens=10,
        total_tokens=30,
    )

    chunk_without_choices = SimpleNamespace(
        choices=None,
        usage=usage,
    )

    chunk_with_text = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=None,
                delta=SimpleNamespace(
                    content="hello",
                    tool_calls=None,
                ),
            )
        ],
        usage=None,
    )

    client.chat.completions.create = AsyncMock(
        return_value=response_stream(
            chunk_without_choices,
            chunk_with_text,
        )
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    metrics = chatbot._new_metrics("reply-chat")
    result = await collect(
        chatbot._chat_stream(
            client,
            "hi",
            [],
            {},
            None,
            Pool(),
            "reply-chat",
            metrics,
        )
    )

    assert {"type": "delta", "text": "hello"} in result
    assert metrics["input_tokens"] == 20
    assert metrics["output_tokens"] == 10
    assert metrics["total_tokens"] == 30


@pytest.mark.asyncio
async def test_chat_stream_finish_reason_length_sets_truncated(monkeypatch):
    client = MagicMock()

    chunk = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="length",
                delta=SimpleNamespace(
                    content="partial",
                    tool_calls=None,
                ),
            )
        ],
        usage=None,
    )

    client.chat.completions.create = AsyncMock(
        return_value=response_stream(chunk)
    )

    metrics = chatbot._new_metrics("reply-length")

    result = await collect(
        chatbot._chat_stream(
            client,
            "hi",
            [],
            {},
            None,
            Pool(),
            "reply-length",
            metrics,
        )
    )

    assert result[0] == {"type": "delta", "text": "partial"}
    assert result[-1] == {
        "type": "done",
        "reply_id": "reply-length",
        "truncated": True,
    }


@pytest.mark.asyncio
async def test_chat_stream_tool_call_with_default_id_and_extra_content(monkeypatch):
    client = MagicMock()

    tc = SimpleNamespace(
        index=None,
        id=None,
        extra_content={"signature": "sig"},
        model_extra=None,
        function=SimpleNamespace(
            name="search_shows",
            arguments='{"query":',
        ),
    )

    tc2 = SimpleNamespace(
        index=None,
        id=None,
        extra_content=None,
        model_extra={"extra_content": {"signature": "sig2"}},
        function=SimpleNamespace(
            name="",
            arguments='"Dune"}',
        ),
    )

    chunk = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=None,
                delta=SimpleNamespace(
                    content=None,
                    tool_calls=[tc, tc2],
                ),
            )
        ],
        usage=None,
    )

    final = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=None,
                delta=SimpleNamespace(
                    content=None,
                    tool_calls=None,
                ),
            )
        ],
        usage=None,
    )

    client.chat.completions.create = AsyncMock(
        side_effect=[
            response_stream(
                chunk,
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason="stop",
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                ),
            ),
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content="after-tool",
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                )
            ),
        ]
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    captured = {}

    async def fake_run_calls(calls, pool, user):
        captured["calls"] = calls
        return [
            {
                "type": "function_call_output",
                "call_id": calls[0].call_id,
                "output": json.dumps({"events": []}),
            }
        ]

    monkeypatch.setattr(chatbot, "_run_calls", fake_run_calls)

    result = await collect(
        chatbot._chat_stream(
            client,
            "Dune",
            [],
            {},
            None,
            Pool(),
            "reply-tool",
            chatbot._new_metrics("reply-tool"),
        )
    )

    assert any(e["type"] == "status" for e in result)
    assert captured["calls"][0].name == "search_shows"
    assert captured["calls"][0].call_id == "call_0_0"
    assert {"type": "delta", "text": "after-tool"} in result


@pytest.mark.asyncio
async def test_chat_stream_tool_output_malformed_json_is_skipped(monkeypatch):
    client = MagicMock()

    client.chat.completions.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=0,
                                        id="c1",
                                        extra_content=None,
                                        model_extra=None,
                                        function=SimpleNamespace(
                                            name="search_shows",
                                            arguments="{}",
                                        ),
                                    )
                                ],
                            ),
                        )
                    ],
                    usage=None,
                ),
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason="stop",
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                ),
            ),
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content="recovered",
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                )
            ),
        ]
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    async def fake_run_calls(*args):
        return [
            {
                "type": "function_call_output",
                "call_id": "c1",
                "output": "{bad-json",
            }
        ]

    monkeypatch.setattr(chatbot, "_run_calls", fake_run_calls)

    result = await collect(
        chatbot._chat_stream(
            client,
            "search",
            [],
            {},
            None,
            Pool(),
            "reply-malformed",
            chatbot._new_metrics("reply-malformed"),
        )
    )

    assert {"type": "delta", "text": "recovered"} in result


@pytest.mark.asyncio
async def test_chat_stream_show_cards_and_direct_reply(monkeypatch):
    client = MagicMock()

    client.chat.completions.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=0,
                                        id="c1",
                                        extra_content=None,
                                        model_extra=None,
                                        function=SimpleNamespace(
                                            name="search_shows",
                                            arguments="{}",
                                        ),
                                    )
                                ],
                            ),
                        )
                    ],
                    usage=None,
                ),
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason="stop",
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                ),
            )
        ]
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c1",
                    "output": json.dumps(
                        {
                            "total_events": 1,
                            "events": [
                                {
                                    "shows": [
                                        {"show_id": "s1", "title": "Dune"},
                                        {"title": "no id"},
                                    ]
                                }
                            ],
                        }
                    ),
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "Dune",
            [],
            {},
            None,
            Pool(),
            "reply-cards",
            chatbot._new_metrics("reply-cards"),
        )
    )

    assert {
        "type": "cards",
        "cards": [{"show_id": "s1", "title": "Dune"}],
    } in result
    assert {
        "type": "delta",
        "text": "Here are the shows I found:",
    } in result
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_chat_stream_direct_show_reply_bad_json_continues(monkeypatch):
    client = MagicMock()

    client.chat.completions.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=0,
                                        id="c1",
                                        extra_content=None,
                                        model_extra=None,
                                        function=SimpleNamespace(
                                            name="search_shows",
                                            arguments="{}",
                                        ),
                                    )
                                ],
                            ),
                        )
                    ],
                    usage=None,
                ),
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason="stop",
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                ),
            ),
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content="model answer",
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                )
            ),
        ]
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c1",
                    "output": "{broken",
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "Dune",
            [],
            {},
            None,
            Pool(),
            "reply-bad-show",
            chatbot._new_metrics("reply-bad-show"),
        )
    )

    assert {"type": "delta", "text": "model answer"} in result


@pytest.mark.asyncio
async def test_chat_stream_loop_exhaustion_after_tool_call(monkeypatch):
    """Exercise the for-loop exhaustion branch without changing production code."""
    client = MagicMock()

    tool_chunk = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=None,
                delta=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            index=0,
                            id="c0",
                            extra_content=None,
                            model_extra=None,
                            function=SimpleNamespace(
                                name="search_shows",
                                arguments="{}",
                            ),
                        )
                    ],
                ),
            )
        ],
        usage=None,
    )

    # A negative MAX_TOOL_ROUNDS makes range(MAX_TOOL_ROUNDS + 1)
    # empty, so the production loop reaches its natural exhaustion path.
    # This specifically covers the false edge of the loop condition.
    client.chat.completions.create = AsyncMock()

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(chatbot, "MAX_TOOL_ROUNDS", -1)
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c0",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "search",
            [],
            {},
            None,
            Pool(),
            "reply-loop-exhaustion",
            chatbot._new_metrics("reply-loop-exhaustion"),
        )
    )

    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_chat_stream_text_when_first_text_timestamp_already_exists(monkeypatch):
    """Cover the false edge of the first_text_at initialization branch."""
    client = MagicMock()

    stream = response_stream(
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    delta=SimpleNamespace(
                        content="Second chunk",
                        tool_calls=None,
                    ),
                )
            ],
            usage=None,
        )
    )
    client.chat.completions.create = AsyncMock(return_value=stream)

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    metrics = chatbot._new_metrics("reply-first-text-already-set")
    metrics["first_text_at"] = 123.0

    result = await collect(
        chatbot._chat_stream(
            client,
            "hello",
            [],
            {},
            None,
            Pool(),
            "reply-first-text-already-set",
            metrics,
        )
    )

    assert {"type": "delta", "text": "Second chunk"} in result
    assert metrics["first_text_at"] == 123.0
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_chat_stream_max_round_with_existing_text_skips_fallback(monkeypatch):
    """At the max tool round, existing text must suppress FALLBACK_REPLY."""
    client = MagicMock()

    stream = response_stream(
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason=None,
                    delta=SimpleNamespace(
                        content="Already answered.",
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id="c0",
                                extra_content=None,
                                model_extra=None,
                                function=SimpleNamespace(
                                    name="search_shows",
                                    arguments="{}",
                                ),
                            )
                        ],
                    ),
                )
            ],
            usage=None,
        )
    )

    client.chat.completions.create = AsyncMock(return_value=stream)

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(chatbot, "MAX_TOOL_ROUNDS", 0)
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c0",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "search",
            [],
            {},
            None,
            Pool(),
            "reply-existing-text-limit",
            chatbot._new_metrics("reply-existing-text-limit"),
        )
    )

    assert {"type": "delta", "text": "Already answered."} in result
    assert {
        "type": "delta",
        "text": chatbot.FALLBACK_REPLY,
    } not in result
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_chat_stream_tool_round_limit_fallback(monkeypatch):
    client = MagicMock()

    streams = []
    for i in range(chatbot.MAX_TOOL_ROUNDS + 1):
        streams.append(
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=0,
                                        id=f"c{i}",
                                        extra_content=None,
                                        model_extra=None,
                                        function=SimpleNamespace(
                                            name="search_shows",
                                            arguments="{}",
                                        ),
                                    )
                                ],
                            ),
                        )
                    ],
                    usage=None,
                ),
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason="stop",
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                ),
            )
        )

    client.chat.completions.create = AsyncMock(side_effect=streams)

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "search",
            [],
            {},
            None,
            Pool(),
            "reply-limit",
            chatbot._new_metrics("reply-limit"),
        )
    )

    assert {
        "type": "delta",
        "text": chatbot.FALLBACK_REPLY,
    } in result


# ---------------------------------------------------------------------------
# Error / done helpers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "exc,expected_reason,expected_message",
    [
        (RuntimeError("Rate limit reached"), "rate_limited", chatbot.BUSY_REPLY),
        (RuntimeError("503 overloaded"), "rate_limited", chatbot.BUSY_REPLY),
        (RuntimeError("ordinary failure"), "failed", chatbot.ERROR_REPLY),
    ],
)
def test_error_event_variants(exc, expected_reason, expected_message):
    event = chatbot._error_event(exc)

    assert event == {
        "type": "error",
        "message": expected_message,
        "reason": expected_reason,
    }


def test_done_variants(monkeypatch):
    assert chatbot._done(False, "r1") == {
        "type": "done",
        "reply_id": "r1",
    }

    assert chatbot._done(True, "r2") == {
        "type": "done",
        "reply_id": "r2",
        "truncated": True,
    }


# ---------------------------------------------------------------------------
# Provider-aware answer / answer_stream dispatch
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_answer_uses_chat_provider_and_joins_deltas(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_get_client", lambda: object())
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    async def fake_chat_stream(*args, **kwargs):
        yield {"type": "delta", "text": "Hello"}
        yield {"type": "status", "tool": "search_shows"}
        yield {"type": "delta", "text": " world"}

    monkeypatch.setattr(chatbot, "_chat_stream", fake_chat_stream)

    assert (
        await chatbot.answer(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
        == "Hello world"
    )


@pytest.mark.asyncio
async def test_answer_chat_provider_propagates_busy_error(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_get_client", lambda: object())
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    async def fake_chat_stream(*args, **kwargs):
        yield {
            "type": "error",
            "message": chatbot.BUSY_REPLY,
            "reason": "rate_limited",
        }

    monkeypatch.setattr(chatbot, "_chat_stream", fake_chat_stream)

    with pytest.raises(
        chatbot.AssistantUnavailable,
        match="busy",
    ) as exc:
        await chatbot.answer("hi", [], {}, None, Pool())

    assert exc.value.busy is True


@pytest.mark.asyncio
async def test_answer_stream_chat_provider_delegates(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_get_client", lambda: object())
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    async def fake_chat_stream(*args, **kwargs):
        yield {"type": "delta", "text": "hello"}
        yield {"type": "done", "reply_id": "r"}

    monkeypatch.setattr(chatbot, "_chat_stream", fake_chat_stream)

    result = await collect(
        chatbot.answer_stream(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert result == [
        {"type": "delta", "text": "hello"},
        {"type": "done", "reply_id": "r"},
    ]

# ---------------------------------------------------------------------------
# Final branch-completion tests
# ---------------------------------------------------------------------------


def test_is_rate_limited_recognises_openai_rate_limit_error(monkeypatch):
    from openai import RateLimitError

    exc = RateLimitError.__new__(RateLimitError)
    assert chatbot._is_rate_limited(exc) is True


def test_is_rate_limited_handles_missing_openai_import(monkeypatch):
    import builtins

    original_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "openai":
            raise ImportError("openai unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert chatbot._is_rate_limited(RuntimeError("ordinary failure")) is False


def test_simple_lookup_login_required():
    assert chatbot._simple_lookup_reply(
        "my bookings",
        "get_my_bookings",
        {"error": "login_required"},
    ) == "Please [log in](/auth/login) to see your bookings and wishlist."


def test_simple_lookup_booking_list_without_view_all_link():
    reply = chatbot._simple_lookup_reply(
        "my bookings",
        "get_my_bookings",
        {
            "bookings": [
                {
                    "event": "Dune",
                    "show_time": "7 PM",
                    "venue": "PVR",
                    "status": "confirmed",
                    "link": "/bookings/1",
                }
            ]
        },
    )
    assert "Dune" in reply
    assert "[View all bookings]" not in reply


def test_simple_lookup_booking_status_false_without_cutoff():
    reply = chatbot._simple_lookup_reply(
        "status",
        "get_booking_status",
        {"can_cancel_now": False},
    )
    assert "[View booking](/bookings)" in reply
    assert "cancellation cutoff" not in reply


def test_simple_lookup_final_fallthrough(monkeypatch):
    monkeypatch.setattr(chatbot, "SIMPLE_LOOKUP_TOOLS", {"sentinel"})
    assert chatbot._simple_lookup_reply("x", "sentinel", {}) is None


@pytest.mark.asyncio
async def test_answer_direct_simple_lookup_returns_without_second_model_call(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(
        return_value=resp(
            [call("get_my_bookings", {})],
            rid="r-direct",
        )
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps(
                        {
                            "bookings": [
                                {
                                    "event": "Dune",
                                    "show_time": "7 PM",
                                    "venue": "PVR",
                                    "status": "confirmed",
                                }
                            ]
                        }
                    ),
                }
            ]
        ),
    )
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    reply = await chatbot.answer("my bookings", [], {}, None, Pool())

    assert "Dune" in reply
    assert client.responses.create.await_count == 1


@pytest.mark.asyncio
async def test_answer_wraps_generic_model_exception(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(side_effect=RuntimeError("model exploded"))

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    with pytest.raises(chatbot.AssistantUnavailable, match="model exploded") as exc_info:
        await chatbot.answer("hi", [], {}, None, Pool())

    assert exc_info.value.busy is False


@pytest.mark.asyncio
async def test_answer_stream_negative_tool_round_count_reaches_fallback(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "MAX_TOOL_ROUNDS", -1)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot.answer_stream(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert result == [
        {"type": "delta", "text": chatbot.FALLBACK_REPLY},
        {"type": "done", "reply_id": result[-1]["reply_id"]},
    ]


@pytest.mark.asyncio
async def test_answer_stream_rate_limit_logs_busy_path(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(side_effect=RuntimeError("rate limit reached"))

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot.answer_stream(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert result == [
        {
            "type": "error",
            "message": chatbot.BUSY_REPLY,
            "reason": "rate_limited",
        }
    ]


@pytest.mark.asyncio
async def test_answer_stream_two_text_deltas_exercises_existing_first_text_path(monkeypatch):
    client = MagicMock()
    client.responses.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(type="response.output_text.delta", delta="hello"),
            SimpleNamespace(type="response.output_text.delta", delta=" world"),
            SimpleNamespace(
                type="response.completed",
                response=resp([], rid="r-text"),
            ),
        )
    )

    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot.answer_stream(
            "hi",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert {"type": "delta", "text": "hello"} in result
    assert {"type": "delta", "text": " world"} in result


@pytest.mark.asyncio
async def test_answer_stream_max_round_with_existing_text_skips_fallback(monkeypatch):
    client = MagicMock()
    streams = []
    for i in range(chatbot.MAX_TOOL_ROUNDS + 1):
        streams.append(
            response_stream(
                SimpleNamespace(
                    type="response.output_text.delta",
                    delta=f"text-{i}",
                ),
                SimpleNamespace(
                    type="response.completed",
                    response=resp(
                        [call("search_shows", {})],
                        rid=f"r{i}",
                    ),
                ),
            )
        )

    client.responses.create = AsyncMock(side_effect=streams)
    monkeypatch.setenv("CHAT_PROVIDER", "openai")
    monkeypatch.setattr(chatbot, "_get_client", lambda: client)
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )

    result = await collect(
        chatbot.answer_stream(
            "search",
            [],
            {},
            None,
            Pool(),
        )
    )

    assert not any(
        e.get("type") == "delta" and e.get("text") == chatbot.FALLBACK_REPLY
        for e in result
    )
    assert result[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_chat_stream_creates_metrics_when_none(monkeypatch):
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason=None,
                        delta=SimpleNamespace(
                            content="hello",
                            tool_calls=None,
                        ),
                    )
                ],
                usage=None,
            )
        )
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot._chat_stream(
            client,
            "hi",
            [],
            {},
            None,
            Pool(),
            "reply-none-metrics",
        )
    )

    assert {"type": "delta", "text": "hello"} in result


@pytest.mark.asyncio
async def test_chat_stream_reasoning_effort_is_passed(monkeypatch):
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason=None,
                        delta=SimpleNamespace(
                            content="hello",
                            tool_calls=None,
                        ),
                    )
                ],
                usage=None,
            )
        )
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setenv("CHAT_REASONING_EFFORT", "high")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    await collect(
        chatbot._chat_stream(
            client,
            "hi",
            [],
            {},
            None,
            Pool(),
            "reply-reasoning",
            chatbot._new_metrics("reply-reasoning"),
        )
    )

    kwargs = client.chat.completions.create.await_args.kwargs
    assert kwargs["reasoning_effort"] == "high"


@pytest.mark.asyncio
async def test_chat_stream_tool_call_with_empty_arguments(monkeypatch):
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        side_effect=[
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=0,
                                        id="c1",
                                        extra_content=None,
                                        model_extra=None,
                                        function=SimpleNamespace(
                                            name="search_shows",
                                            arguments="",
                                        ),
                                    )
                                ],
                            ),
                        )
                    ],
                    usage=None,
                )
            ),
            response_stream(
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            finish_reason=None,
                            delta=SimpleNamespace(
                                content="done",
                                tool_calls=None,
                            ),
                        )
                    ],
                    usage=None,
                )
            ),
        ]
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c1",
                    "output": json.dumps({"events": []}),
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "search",
            [],
            {},
            None,
            Pool(),
            "reply-empty-args",
            chatbot._new_metrics("reply-empty-args"),
        )
    )

    assert {"type": "delta", "text": "done"} in result


@pytest.mark.asyncio
async def test_chat_stream_includes_upcoming_show_cards(monkeypatch):
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason=None,
                        delta=SimpleNamespace(
                            content=None,
                            tool_calls=[
                                SimpleNamespace(
                                    index=0,
                                    id="c1",
                                    extra_content=None,
                                    model_extra=None,
                                    function=SimpleNamespace(
                                        name="get_event_details",
                                        arguments="{}",
                                    ),
                                )
                            ],
                        ),
                    )
                ],
                usage=None,
            ),
        )
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())
    monkeypatch.setattr(
        chatbot,
        "_run_calls",
        AsyncMock(
            return_value=[
                {
                    "type": "function_call_output",
                    "call_id": "c1",
                    "output": json.dumps(
                        {
                            "upcoming_shows": [
                                {"show_id": "s-up", "title": "Concert"},
                                {"title": "missing id"},
                            ]
                        }
                    ),
                }
            ]
        ),
    )

    result = await collect(
        chatbot._chat_stream(
            client,
            "concert",
            [],
            {},
            None,
            Pool(),
            "reply-upcoming",
            chatbot._new_metrics("reply-upcoming"),
        )
    )

    cards = next(e for e in result if e["type"] == "cards")
    assert cards["cards"] == [{"show_id": "s-up", "title": "Concert"}]


@pytest.mark.asyncio
async def test_chat_stream_exception_yields_error_event(monkeypatch):
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        side_effect=RuntimeError("chat backend failed")
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot._chat_stream(
            client,
            "hi",
            [],
            {},
            None,
            Pool(),
            "reply-chat-error",
            chatbot._new_metrics("reply-chat-error"),
        )
    )

    assert result == [
        {
            "type": "error",
            "message": chatbot.ERROR_REPLY,
            "reason": "failed",
        }
    ]


@pytest.mark.asyncio
async def test_chat_stream_no_text_no_tools_uses_fallback(monkeypatch):
    client = MagicMock()
    client.chat.completions.create = AsyncMock(
        return_value=response_stream(
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason="stop",
                        delta=SimpleNamespace(
                            content=None,
                            tool_calls=None,
                        ),
                    )
                ],
                usage=None,
            )
        )
    )

    monkeypatch.setenv("CHAT_PROVIDER", "ollama")
    monkeypatch.setattr(chatbot, "_schedule_reply_log", MagicMock())

    result = await collect(
        chatbot._chat_stream(
            client,
            "hi",
            [],
            {},
            None,
            Pool(),
            "reply-fallback",
            chatbot._new_metrics("reply-fallback"),
        )
    )

    assert {"type": "delta", "text": chatbot.FALLBACK_REPLY} in result
    assert result[-1]["type"] == "done"
