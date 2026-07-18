"""Tests for pre-publish forum moderation (T-C2.1, T-C2.2, AC-C3, AC-C5)."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.core.config import settings
from app.modules.analysis.hybrid_detector import HybridDetector
from app.modules.analysis.provider import MockLLMProvider
from app.modules.forum.moderation import ModerationRejected, moderate_or_raise
from app.modules.queue import semaphore as semaphore_module
from app.modules.queue.semaphore import model_call_slot


@pytest.fixture(autouse=True)
def _mock_provider(monkeypatch):
    """Default every test to the mock provider; each test restores it (monkeypatch)."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(settings, "MOCK_LLM_DELAY_MS", 0)


# ---------------------------------------------------------------------------
# AC-C3 — mock provider path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_harmful_fixture_is_blocked_with_a_reason():
    with pytest.raises(ModerationRejected) as exc_info:
        await moderate_or_raise("this post says [HARMFUL-FIXTURE] right here")
    reason = exc_info.value.detail["reason"]
    assert isinstance(reason, str) and reason.strip()


@pytest.mark.asyncio
async def test_benign_text_passes():
    assert await moderate_or_raise("Excited to share my thesis chapter with the group!") is None


@pytest.mark.asyncio
async def test_empty_and_whitespace_text_passes():
    assert await moderate_or_raise("") is None
    assert await moderate_or_raise("   \n\t  ") is None


@pytest.mark.asyncio
async def test_lexicon_term_blocks_without_a_model_call(monkeypatch):
    classify_mock = AsyncMock(return_value="ok")
    monkeypatch.setattr(MockLLMProvider, "classify", classify_mock)

    with pytest.raises(ModerationRejected):
        await moderate_or_raise("go kill yourself, nobody wants you here")

    classify_mock.assert_not_called()


@pytest.mark.asyncio
async def test_provider_flagged_text_blocks_when_lexicon_is_clean(monkeypatch):
    # Passes the lexicon (no denylist substring) but the mock classifier
    # recognizes it as one of its harmful fixture phrases.
    text = "you people don't belong here"
    for term in ["kill", "faggot", "tranny", "kys", "subhuman", "cure", "therapy"]:
        assert term not in text.lower()

    with pytest.raises(ModerationRejected) as exc_info:
        await moderate_or_raise(text)
    assert exc_info.value.detail["reason"]


# ---------------------------------------------------------------------------
# HybridDetector (vLLM) path — classifies against the base model
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hybrid_provider_lexicon_still_blocks(monkeypatch):
    # Lexicon fires before the model — no classify call needed.
    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")
    classify_mock = AsyncMock(return_value="ok")
    monkeypatch.setattr(HybridDetector, "classify", classify_mock)
    with pytest.raises(ModerationRejected):
        await moderate_or_raise("kys, you don't deserve to be here")
    classify_mock.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_provider_benign_passes_via_base_model(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")
    classify_mock = AsyncMock(return_value="ok")
    monkeypatch.setattr(HybridDetector, "classify", classify_mock)

    assert await moderate_or_raise("Looking forward to the reading group tonight.") is None
    classify_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_hybrid_provider_harmful_verdict_blocks(monkeypatch):
    # Clean of lexicon terms, but the base-model classifier flags it.
    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")
    monkeypatch.setattr(HybridDetector, "classify", AsyncMock(return_value="harmful"))
    with pytest.raises(ModerationRejected):
        await moderate_or_raise("people like you are ruining this field")


# ---------------------------------------------------------------------------
# AC-C5 — moderation shares the semaphore with document-queue load
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_moderation_and_queue_share_semaphore_without_deadlock_or_starvation(monkeypatch):
    monkeypatch.setattr(settings, "MOCK_LLM_DELAY_MS", 30)
    monkeypatch.setattr(settings, "QUEUE_MAX_CONCURRENT", 2)
    semaphore_module._semaphore = None

    state = {"cur": 0, "peak": 0}
    queue_done = {"count": 0}

    orig_classify = MockLLMProvider.classify

    async def instrumented_classify(self, text):
        state["cur"] += 1
        state["peak"] = max(state["peak"], state["cur"])
        try:
            return await orig_classify(self, text)
        finally:
            state["cur"] -= 1

    monkeypatch.setattr(MockLLMProvider, "classify", instrumented_classify)

    async def queue_worker():
        async with model_call_slot():
            state["cur"] += 1
            state["peak"] = max(state["peak"], state["cur"])
            await asyncio.sleep(0.03)
            state["cur"] -= 1
        queue_done["count"] += 1

    moderation_calls = [
        moderate_or_raise(f"friendly forum message number {i}") for i in range(8)
    ]
    queue_calls = [queue_worker() for _ in range(4)]

    try:
        await asyncio.wait_for(asyncio.gather(*moderation_calls, *queue_calls), timeout=5)
    finally:
        semaphore_module._semaphore = None

    assert state["peak"] <= 2, state          # never oversubscribed (CONTRACT-SEM)
    assert queue_done["count"] == 4           # queue-side calls all finished, not starved


# ---------------------------------------------------------------------------
# Base-model verdict parsing + fail-open (VLLMClient.classify)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("HARMFUL", "harmful"),
        ("harmful.", "harmful"),
        ("Harmful content", "harmful"),
        ("SAFE", "ok"),
        ("safe", "ok"),
        ("not harmful", "ok"),      # negation must not match the substring
        ("This is not harmful.", "ok"),
        ("", "ok"),                  # empty / ambiguous → fail-open
        ("   ", "ok"),
    ],
)
def test_parse_moderation_verdict(reply, expected):
    from app.modules.analysis.llm_client import parse_moderation_verdict

    assert parse_moderation_verdict(reply) == expected


@pytest.mark.asyncio
async def test_classify_fails_open_when_breaker_open():
    """A model outage must not block the forum — classify returns 'ok' (NFR-X6)."""
    from app.modules.analysis.circuit_breaker import vllm_breaker
    from app.modules.analysis.llm_client import VLLMClient

    vllm_breaker.open()
    try:
        assert await VLLMClient().classify("anything at all") == "ok"
    finally:
        vllm_breaker.close()


@pytest.mark.asyncio
async def test_classify_times_out_fast_and_fails_open(monkeypatch):
    """A slow/cold model must not hold the submit request: classify is wall-clock
    bounded and fails open, so the post is never lost to a client disconnect."""
    import time as _time

    from app.modules.analysis import llm_client
    from app.modules.analysis.llm_client import VLLMClient

    monkeypatch.setattr(settings, "MODERATION_TIMEOUT_S", 0.05)

    class _HangingClient:  # stands in for a cold Modal endpoint that never answers
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k):
            await asyncio.sleep(5)

    monkeypatch.setattr(llm_client.httpx, "AsyncClient", _HangingClient)

    t0 = _time.monotonic()
    verdict = await VLLMClient().classify("some subtle text the lexicon misses")
    assert verdict == "ok"
    assert _time.monotonic() - t0 < 2, "classify did not honor the short timeout"
