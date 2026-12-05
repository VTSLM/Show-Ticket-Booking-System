import json
import pytest
from unittest.mock import AsyncMock, MagicMock

import services.ai_review_summary_service as svc


@pytest.fixture(autouse=True)
def reset_client():
    old = svc._client
    yield
    svc._client = old


def test_client_or_raise_without_api_key(monkeypatch):
    svc._client = None
    monkeypatch.setenv("CHAT_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY is not configured"):
        svc._client_or_raise()


def test_client_or_raise_creates_and_reuses_client(monkeypatch):
    svc._client = None
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    fake_client = object()
    calls = []

    monkeypatch.setattr(
        svc, "AsyncOpenAI", lambda api_key, base_url=None: calls.append((api_key, base_url)) or fake_client
    )

    assert svc._client_or_raise() is fake_client
    assert svc._client_or_raise() is fake_client
    assert calls == [("test-key", None)]


@pytest.mark.asyncio
async def test_call_json_returns_parsed_json(monkeypatch):
    response = MagicMock()
    response.choices = [MagicMock(message=MagicMock(content='  {"answer": "ok"}  '))]
    create = AsyncMock(return_value=response)
    client = MagicMock()
    client.chat.completions.create = create
    monkeypatch.setattr(svc, "_client_or_raise", lambda: client)
    monkeypatch.setenv("CHAT_PROVIDER", "openai")

    result = await svc._call_json("instructions", '{"input": 1}')

    assert result == {"answer": "ok"}
    create.assert_awaited_once_with(
        model=svc._model(),
        messages=[
            {"role": "system", "content": "instructions"},
            {"role": "user", "content": '{"input": 1}'},
        ],
    )


@pytest.mark.asyncio
async def test_call_json_invalid_json_raises_runtime_error(monkeypatch):
    response = MagicMock()
    response.choices = [MagicMock(message=MagicMock(content="not-json"))]
    create = AsyncMock(return_value=response)
    client = MagicMock()
    client.chat.completions.create = create
    monkeypatch.setattr(svc, "_client_or_raise", lambda: client)
    monkeypatch.setenv("CHAT_PROVIDER", "openai")

    with pytest.raises(RuntimeError, match="AI returned invalid JSON: not-json") as exc:
        await svc._call_json("instructions", "payload")

    assert isinstance(exc.value.__cause__, json.JSONDecodeError)


@pytest.mark.asyncio
async def test_summarize_chunk_serializes_reviews_and_truncates(monkeypatch):
    captured = {}

    async def fake_call(instructions, payload):
        captured["instructions"] = instructions
        captured["payload"] = payload
        return {"audience_summary": "ok"}

    monkeypatch.setattr(svc, "_call_json", fake_call)
    monkeypatch.setattr(svc, "MAX_REVIEW_CHARS", 5)

    reviews = [
        {
            "review_type": "audience",
            "rating": 8,
            "headline": "Great",
            "content": "abcdefghij",
        },
        {
            "review_type": "critic",
            "rating": 9.5,
            "headline": "Excellent",
            "content": "short",
        },
    ]

    result = await svc.summarize_chunk(reviews)

    assert result == {"audience_summary": "ok"}
    payload = json.loads(captured["payload"])
    assert payload == [
        {
            "type": "audience",
            "rating": 8.0,
            "headline": "Great",
            "content": "abcde",
        },
        {
            "type": "critic",
            "rating": 9.5,
            "headline": "Excellent",
            "content": "short",
        },
    ]
    assert "ONLY valid JSON" in captured["instructions"]


@pytest.mark.asyncio
async def test_summarize_chunk_propagates_call_error(monkeypatch):
    monkeypatch.setattr(
        svc,
        "_call_json",
        AsyncMock(side_effect=RuntimeError("AI unavailable")),
    )

    with pytest.raises(RuntimeError, match="AI unavailable"):
        await svc.summarize_chunk(
            [
                {
                    "review_type": "audience",
                    "rating": 7,
                    "headline": "Okay",
                    "content": "review",
                }
            ]
        )


@pytest.mark.asyncio
async def test_synthesize_summaries_serializes_partials(monkeypatch):
    captured = {}

    async def fake_call(instructions, payload):
        captured["instructions"] = instructions
        captured["payload"] = payload
        return {"overall_summary": "combined"}

    monkeypatch.setattr(svc, "_call_json", fake_call)
    partials = [
        {"audience_summary": "A", "audience_liked": ["Acting"]},
        {"critic_summary": "C", "critic_liked": ["Direction"]},
    ]

    result = await svc.synthesize_summaries(partials)

    assert result == {"overall_summary": "combined"}
    assert json.loads(captured["payload"]) == partials
    assert "exactly this schema" in captured["instructions"]


@pytest.mark.asyncio
async def test_synthesize_summaries_propagates_call_error(monkeypatch):
    monkeypatch.setattr(
        svc,
        "_call_json",
        AsyncMock(side_effect=RuntimeError("bad response")),
    )

    with pytest.raises(RuntimeError, match="bad response"):
        await svc.synthesize_summaries([])


@pytest.mark.asyncio
async def test_generate_summary_empty_reviews_returns_default(monkeypatch):
    summarize = AsyncMock()
    synthesize = AsyncMock()
    monkeypatch.setattr(svc, "summarize_chunk", summarize)
    monkeypatch.setattr(svc, "synthesize_summaries", synthesize)

    result = await svc.generate_summary([])

    assert result == {
        "audience_summary": "No audience reviews are available yet.",
        "critic_summary": "No critic reviews are available yet.",
        "overall_summary": "There are not enough published reviews to generate an AI overview.",
        "audience_liked": [],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }
    summarize.assert_not_awaited()
    synthesize.assert_not_awaited()


@pytest.mark.asyncio
async def test_generate_summary_single_chunk_returns_partial(monkeypatch):
    reviews = [{"id": 1}]
    partial = {"audience_summary": "single"}
    summarize = AsyncMock(return_value=partial)
    synthesize = AsyncMock()
    monkeypatch.setattr(svc, "REVIEWS_PER_CHUNK", 40)
    monkeypatch.setattr(svc, "summarize_chunk", summarize)
    monkeypatch.setattr(svc, "synthesize_summaries", synthesize)

    result = await svc.generate_summary(reviews)

    assert result is partial
    summarize.assert_awaited_once_with(reviews)
    synthesize.assert_not_awaited()


@pytest.mark.asyncio
async def test_generate_summary_multiple_chunks_synthesizes(monkeypatch):
    reviews = [{"id": i} for i in range(5)]
    partials = [
        {"audience_summary": "first"},
        {"audience_summary": "second"},
        {"audience_summary": "third"},
    ]
    summarize = AsyncMock(side_effect=partials)
    synthesize = AsyncMock(return_value={"overall_summary": "final"})
    monkeypatch.setattr(svc, "REVIEWS_PER_CHUNK", 2)
    monkeypatch.setattr(svc, "summarize_chunk", summarize)
    monkeypatch.setattr(svc, "synthesize_summaries", synthesize)

    result = await svc.generate_summary(reviews)

    assert result == {"overall_summary": "final"}
    assert summarize.await_args_list[0].args == ([{"id": 0}, {"id": 1}],)
    assert summarize.await_args_list[1].args == ([{"id": 2}, {"id": 3}],)
    assert summarize.await_args_list[2].args == ([{"id": 4}],)
    synthesize.assert_awaited_once_with(partials)


@pytest.mark.asyncio
async def test_generate_summary_propagates_chunk_failure(monkeypatch):
    monkeypatch.setattr(
        svc,
        "summarize_chunk",
        AsyncMock(side_effect=RuntimeError("chunk failed")),
    )
    monkeypatch.setattr(svc, "REVIEWS_PER_CHUNK", 40)

    with pytest.raises(RuntimeError, match="chunk failed"):
        await svc.generate_summary([{"id": 1}])
