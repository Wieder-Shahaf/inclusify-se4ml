"""Tests for pre-publish forum moderation (T-C2.1, T-C2.2, AC-C3, AC-C5)."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.core.config import settings
from app.modules.analysis.hybrid_detector import HybridDetector
from app.modules.analysis.provider import MockLLMProvider
from app.modules.forum.moderation import (
    ModerationRejected,
    ModerationUnavailable,
    moderate_or_raise,
)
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
# Base-model verdict parsing + fail-CLOSED (VLLMClient.classify)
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
async def test_classify_reports_unavailable_when_breaker_open():
    """A model outage must never read as approval — classify says 'unavailable'.

    Previously this returned "ok" (fail-open), which published unchecked
    content for the whole 60s the breaker stayed open.
    """
    from app.modules.analysis.circuit_breaker import vllm_breaker
    from app.modules.analysis.llm_client import VLLMClient

    vllm_breaker.open()
    try:
        assert await VLLMClient().classify("anything at all") == "unavailable"
    finally:
        vllm_breaker.close()


@pytest.mark.asyncio
async def test_classify_times_out_and_fails_closed(monkeypatch):
    """A model that never answers must NOT be treated as approval.

    classify stays wall-clock bounded (it can't hang forever), but on hitting
    that bound it reports "unavailable" so the caller refuses the write. The
    production bound is 240s — long enough to out-wait a GPU cold start; this
    test shrinks it purely to keep the suite fast.
    """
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
    assert verdict == "unavailable", "a timed-out classify must never read as approval"
    assert _time.monotonic() - t0 < 2, "classify did not honor its timeout"


# ---------------------------------------------------------------------------
# Fail-closed: no verdict → no publish (the cold-start hole)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unreachable_classifier_refuses_the_write(monkeypatch):
    """THE regression: a classifier that can't be reached must NOT approve.

    The old behaviour returned "ok" on a cold start / timeout / open breaker,
    so subtle harmful content the ~15-term lexicon misses was published. Now
    the seam raises 503 and nothing reaches the DB.
    """
    monkeypatch.setattr(
        MockLLMProvider, "classify", AsyncMock(return_value="unavailable")
    )

    with pytest.raises(ModerationUnavailable) as exc_info:
        await moderate_or_raise("subtle harmful text the lexicon does not catch")

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail["code"] == "moderation_unavailable"
    # The user is told to wait, not that their content was judged harmful.
    assert "few minutes" in exc_info.value.detail["reason"]


@pytest.mark.asyncio
async def test_lexicon_still_blocks_without_the_model(monkeypatch):
    """An unreachable model must not downgrade a lexicon hit to 'unavailable' —
    an obvious slur is still a 422 block, and never calls the model at all."""
    classify = AsyncMock(return_value="unavailable")
    monkeypatch.setattr(MockLLMProvider, "classify", classify)

    with pytest.raises(ModerationRejected) as exc_info:
        await moderate_or_raise("go kill yourself")

    assert exc_info.value.status_code == 422
    classify.assert_not_called()


@pytest.mark.asyncio
async def test_only_a_real_ok_verdict_publishes(monkeypatch):
    """The approval path is unchanged: a genuine 'ok' still passes silently."""
    monkeypatch.setattr(MockLLMProvider, "classify", AsyncMock(return_value="ok"))
    assert await moderate_or_raise("Looking forward to the reading group!") is None


def test_moderation_timeout_outwaits_a_cold_start():
    """Guard the config itself: the bound that caused the bug was 8s against a
    ~2-3 min GPU cold start. It must out-wait a cold start and stay under
    nginx's 300s proxy_read_timeout (see nginx/nginx.conf)."""
    assert settings.MODERATION_TIMEOUT_S >= 180, (
        "moderation timeout must out-wait a ~2-3 min GPU cold start, "
        "or every first write after idle is refused"
    )
    assert settings.MODERATION_TIMEOUT_S < 300, (
        "must stay under nginx proxy_read_timeout (300s) or the edge 504s first"
    )
