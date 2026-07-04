"""
Tests for T-A3.4 + T-A4.4 — analyze-path resilience (AC-A5, NFR-A3).

Covers:
- breaker already open (detector skipped every call) → clean 503 + Retry-After
- every LLM call failed (breaker opened mid-run) → clean 503
- partial success → 200 with partial results (unchanged product behavior)
- provider raises + fallback flag on → HybridDetector answers (200)
- provider raises + fallback flag off → clean 503, no crash
- mock provider healthy → 200 (503 gate never fires for non-vLLM providers)
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.config import settings
from app.modules.analysis.call_metrics import CallMetrics
from app.modules.analysis.hybrid_detector import HybridDetector
from app.modules.analysis.provider import MockLLMProvider
from app.modules.analysis.router import Issue


def _issue():
    return Issue(
        flagged_text="homosexual",
        severity="outdated",
        type="Outdated Terminology",
        description="Test",
        start=0,
        end=10,
        confidence=0.9,
    )


def _metrics(calls=0, successes=0, trips=0):
    m = CallMetrics(total_sentences=max(calls, 1))
    m.llm_calls = calls
    m.llm_successes = successes
    m.llm_errors = calls - successes
    m.circuit_breaker_trips = trips
    return m


def _hybrid_returning(issues, metrics):
    det = HybridDetector.__new__(HybridDetector)  # no VLLMClient needed
    det.analyze = AsyncMock(return_value=(issues, "llm", metrics))
    return det


_BODY = {"text": "The homosexual lifestyle.", "private_mode": True}


@pytest.mark.asyncio
async def test_breaker_open_returns_clean_503(test_client):
    det = _hybrid_returning([], _metrics(calls=0, successes=0))
    open_breaker = MagicMock(current_state="open")
    with patch("app.modules.analysis.router._provider", det), \
         patch("app.modules.analysis.router.vllm_breaker", open_breaker):
        resp = await test_client.post("/api/v1/analysis/analyze", json=_BODY)

    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "analysis_unavailable"
    assert resp.headers["retry-after"] == str(settings.VLLM_CIRCUIT_RESET_TIMEOUT)


@pytest.mark.asyncio
async def test_all_llm_calls_failed_returns_503(test_client):
    det = _hybrid_returning([], _metrics(calls=3, successes=0, trips=1))
    with patch("app.modules.analysis.router._provider", det):
        resp = await test_client.post("/api/v1/analysis/analyze", json=_BODY)

    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "analysis_unavailable"


@pytest.mark.asyncio
async def test_partial_success_still_returns_200(test_client):
    det = _hybrid_returning([_issue()], _metrics(calls=3, successes=1))
    with patch("app.modules.analysis.router._provider", det):
        resp = await test_client.post("/api/v1/analysis/analyze", json=_BODY)

    assert resp.status_code == 200
    assert len(resp.json()["issues_found"]) == 1


@pytest.mark.asyncio
async def test_provider_failure_falls_back_to_hybrid(test_client):
    broken = MagicMock()
    broken.analyze = AsyncMock(side_effect=RuntimeError("sidecar down"))
    with patch("app.modules.analysis.router._provider", broken), \
         patch.object(
             HybridDetector, "analyze",
             AsyncMock(return_value=([_issue()], "llm", _metrics(calls=1, successes=1))),
         ):
        resp = await test_client.post("/api/v1/analysis/analyze", json=_BODY)

    assert resp.status_code == 200
    assert len(resp.json()["issues_found"]) == 1


@pytest.mark.asyncio
async def test_provider_failure_with_fallback_disabled_returns_503(test_client, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_FALLBACK_TO_HYBRID", False)
    broken = MagicMock()
    broken.analyze = AsyncMock(side_effect=RuntimeError("sidecar down"))
    with patch("app.modules.analysis.router._provider", broken):
        resp = await test_client.post("/api/v1/analysis/analyze", json=_BODY)

    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "analysis_unavailable"


@pytest.mark.asyncio
async def test_mock_provider_clean_text_is_not_flagged_unavailable(test_client):
    # MockLLM on clean text records zero calls — must NOT trip the 503 gate
    # even if the (unrelated) vLLM breaker happens to be open.
    open_breaker = MagicMock(current_state="open")
    with patch("app.modules.analysis.router._provider", MockLLMProvider()), \
         patch("app.modules.analysis.router.vllm_breaker", open_breaker):
        resp = await test_client.post(
            "/api/v1/analysis/analyze",
            json={"text": "Perfectly inclusive academic text.", "private_mode": True},
        )

    assert resp.status_code == 200
    assert resp.json()["issues_found"] == []
