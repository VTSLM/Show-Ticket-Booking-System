import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import services.ai_review_summary_service as service


@pytest.fixture(autouse=True)
def reset_client():
    """Reset the cached AI client before and after every test."""
    service._client = None
    yield
    service._client = None


# ---------------------------------------------------------------------------
# _provider()
# ---------------------------------------------------------------------------

def test_provider_returns_configured_provider(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")

    assert service._provider() == "groq"


def test_provider_defaults_to_openai(monkeypatch):
    monkeypatch.delenv("CHAT_PROVIDER", raising=False)

    assert service._provider() == "openai"


def test_provider_falls_back_to_openai_for_unknown_provider(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "unknown-provider")

    assert service._provider() == "openai"


# ---------------------------------------------------------------------------
# _model()
# ---------------------------------------------------------------------------

def test_model_uses_chat_model(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setenv("CHAT_MODEL", "custom-model")

    assert service._model() == "custom-model"


def test_model_falls_back_to_openai_review_model(monkeypatch):
    monkeypatch.delenv("CHAT_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_REVIEW_MODEL", "review-model")

    assert service._model() == "review-model"


def test_model_uses_provider_default(monkeypatch):
    monkeypatch.delenv("CHAT_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_REVIEW_MODEL", raising=False)
    monkeypatch.setenv("CHAT_PROVIDER", "groq")

    assert service._model() == "openai/gpt-oss-120b"


# ---------------------------------------------------------------------------
# _client_or_raise()
# ---------------------------------------------------------------------------

def test_client_or_raise_raises_when_api_key_missing(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not configured"):
        service._client_or_raise()


def test_client_or_raise_creates_groq_client(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    with patch(
        "services.ai_review_summary_service.AsyncOpenAI"
    ) as mock_client:
        result = service._client_or_raise()

    mock_client.assert_called_once_with(
        api_key="test-groq-key",
        base_url="https://api.groq.com/openai/v1",
    )
    assert result == mock_client.return_value


def test_client_or_raise_reuses_existing_client(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    with patch(
        "services.ai_review_summary_service.AsyncOpenAI"
    ) as mock_client:
        first = service._client_or_raise()
        second = service._client_or_raise()

    assert first is second
    mock_client.assert_called_once()


# ---------------------------------------------------------------------------
# _call_json()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_call_json_returns_parsed_json(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("CHAT_MODEL", "test-model")

    mock_response = MagicMock()
    mock_response.choices[0].message.content = json.dumps(
        {
            "audience_summary": "Great movie",
            "critic_summary": "Strong performances",
        }
    )

    mock_client = MagicMock()
    mock_client.chat.completions.create = AsyncMock(
        return_value=mock_response
    )

    service._client = mock_client

    result = await service._call_json(
        "Return JSON",
        '{"review": "Excellent"}',
    )

    assert result == {
        "audience_summary": "Great movie",
        "critic_summary": "Strong performances",
    }

    mock_client.chat.completions.create.assert_awaited_once_with(
        model="test-model",
        messages=[
            {"role": "system", "content": "Return JSON"},
            {"role": "user", "content": '{"review": "Excellent"}'},
        ],
    )


@pytest.mark.asyncio
async def test_call_json_raises_for_invalid_json(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    mock_response = MagicMock()
    mock_response.choices[0].message.content = "not valid json"

    mock_client = MagicMock()
    mock_client.chat.completions.create = AsyncMock(
        return_value=mock_response
    )

    service._client = mock_client

    with pytest.raises(RuntimeError, match="AI returned invalid JSON"):
        await service._call_json(
            "Return JSON",
            '{"review": "Excellent"}',
        )


# ---------------------------------------------------------------------------
# summarize_chunk()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_summarize_chunk_serializes_reviews(monkeypatch):
    review = {
        "review_type": "audience",
        "rating": 5,
        "headline": "Excellent movie",
        "content": "The movie was excellent and the acting was great.",
    }

    expected_response = {
        "audience_summary": "Audience enjoyed it.",
        "critic_summary": "No critic reviews.",
        "overall_summary": "Very positive.",
        "audience_liked": ["Acting"],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }

    with patch(
        "services.ai_review_summary_service._call_json",
        new=AsyncMock(return_value=expected_response),
    ) as mock_call:
        result = await service.summarize_chunk([review])

    assert result == expected_response

    mock_call.assert_awaited_once()

    instructions, payload = mock_call.await_args.args

    assert "movie/show review analyst" in instructions

    serialized = json.loads(payload)

    assert serialized == [
        {
            "type": "audience",
            "rating": 5.0,
            "headline": "Excellent movie",
            "content": "The movie was excellent and the acting was great.",
        }
    ]


@pytest.mark.asyncio
async def test_summarize_chunk_truncates_long_review(monkeypatch):
    monkeypatch.setattr(
        service,
        "MAX_REVIEW_CHARS",
        10,
    )

    review = {
        "review_type": "critic",
        "rating": 4,
        "headline": "Good",
        "content": "This is a very long review that must be truncated.",
    }

    with patch(
        "services.ai_review_summary_service._call_json",
        new=AsyncMock(return_value={"overall_summary": "Good"}),
    ) as mock_call:
        await service.summarize_chunk([review])

    _, payload = mock_call.await_args.args
    serialized = json.loads(payload)

    assert serialized[0]["content"] == "This is a "


# ---------------------------------------------------------------------------
# synthesize_summaries()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_synthesize_summaries_calls_ai():
    partials = [
        {
            "audience_summary": "Audience liked the acting.",
            "critic_summary": "Critics praised the direction.",
            "overall_summary": "Positive.",
            "audience_liked": ["Acting"],
            "audience_disliked": [],
            "critic_liked": ["Direction"],
            "critic_disliked": [],
        },
        {
            "audience_summary": "Audience liked the visuals.",
            "critic_summary": "Critics liked the writing.",
            "overall_summary": "Mostly positive.",
            "audience_liked": ["Visuals"],
            "audience_disliked": [],
            "critic_liked": ["Writing"],
            "critic_disliked": [],
        },
    ]

    expected = {
        "audience_summary": "Audience liked the movie.",
        "critic_summary": "Critics liked the movie.",
        "overall_summary": "Overall positive.",
        "audience_liked": ["Acting", "Visuals"],
        "audience_disliked": [],
        "critic_liked": ["Direction", "Writing"],
        "critic_disliked": [],
    }

    with patch(
        "services.ai_review_summary_service._call_json",
        new=AsyncMock(return_value=expected),
    ) as mock_call:
        result = await service.synthesize_summaries(partials)

    assert result == expected
    mock_call.assert_awaited_once()

    instructions, payload = mock_call.await_args.args

    assert "final AI review overview" in instructions
    assert json.loads(payload) == partials


# ---------------------------------------------------------------------------
# generate_summary()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_generate_summary_returns_empty_result_for_no_reviews():
    result = await service.generate_summary([])

    assert result == {
        "audience_summary": "No audience reviews are available yet.",
        "critic_summary": "No critic reviews are available yet.",
        "overall_summary": (
            "There are not enough published reviews to generate an AI overview."
        ),
        "audience_liked": [],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }


@pytest.mark.asyncio
async def test_generate_summary_returns_single_partial_without_synthesis():
    reviews = [
        {
            "review_type": "audience",
            "rating": 5,
            "headline": "Excellent",
            "content": "Great movie.",
        }
    ]

    partial = {
        "audience_summary": "Audience loved it.",
        "critic_summary": "No critic reviews.",
        "overall_summary": "Positive.",
        "audience_liked": ["Acting"],
        "audience_disliked": [],
        "critic_liked": [],
        "critic_disliked": [],
    }

    with patch(
        "services.ai_review_summary_service.summarize_chunk",
        new=AsyncMock(return_value=partial),
    ) as mock_chunk, patch(
        "services.ai_review_summary_service.synthesize_summaries",
        new=AsyncMock(),
    ) as mock_synthesis:
        result = await service.generate_summary(reviews)

    assert result == partial
    mock_chunk.assert_awaited_once_with(reviews)
    mock_synthesis.assert_not_awaited()


@pytest.mark.asyncio
async def test_generate_summary_chunks_large_review_set(monkeypatch):
    monkeypatch.setattr(service, "REVIEWS_PER_CHUNK", 2)

    reviews = [
        {
            "review_type": "audience",
            "rating": 5,
            "headline": f"Review {i}",
            "content": f"Content {i}",
        }
        for i in range(5)
    ]

    partials = [
        {"overall_summary": "Chunk 1"},
        {"overall_summary": "Chunk 2"},
        {"overall_summary": "Chunk 3"},
    ]

    with patch(
        "services.ai_review_summary_service.summarize_chunk",
        new=AsyncMock(side_effect=partials),
    ) as mock_chunk, patch(
        "services.ai_review_summary_service.synthesize_summaries",
        new=AsyncMock(return_value={"overall_summary": "Final"}),
    ) as mock_synthesis:
        result = await service.generate_summary(reviews)

    assert result == {"overall_summary": "Final"}

    assert mock_chunk.await_count == 3

    mock_chunk.assert_any_await(reviews[0:2])
    mock_chunk.assert_any_await(reviews[2:4])
    mock_chunk.assert_any_await(reviews[4:5])

    mock_synthesis.assert_awaited_once_with(partials)