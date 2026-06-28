"""Analysis provider seam (CONTRACT-AGENT, T-A4.1).

Selects the analysis provider behind a stable async ``analyze()`` interface via
the ``LLM_PROVIDER`` setting:

- ``"vllm"`` (default): ``HybridDetector`` → vLLM. The product path, unchanged.
- ``"mock"``: ``MockLLMProvider`` — deterministic, no GPU/keys, optional
  artificial per-call delay. For local dev and the graded concurrency tests
  (queue/forum), exactly as the staff brief suggests ("mock LLM with delay").

The P3 audit-agent (LangGraph, ``run_audit``/``classify_span`` over HTTP) is a
future provider that slots in here behind the same interface.
# ponytail: agent + moderation methods added when P3 / Epic C wire them, not before.
"""
import asyncio
import logging
from typing import Optional, Protocol, TYPE_CHECKING

from app.core.config import settings
from app.modules.analysis.call_metrics import CallMetrics

if TYPE_CHECKING:
    from app.modules.analysis.router import Issue

logger = logging.getLogger(__name__)


class AnalysisProvider(Protocol):
    """The stable seam every analysis provider implements (drop-in for the router)."""

    async def analyze(
        self,
        text: str,
        language: str = "auto",
        chunks: Optional[list[str]] = None,
    ) -> tuple[list["Issue"], str, CallMetrics]:
        ...


# Tiny built-in fixture — NOT the model. Just enough deterministic output for
# local dev and the concurrency tests to have something real to run against.
# ponytail: fixture list; real detection is the vllm provider.
_MOCK_TERMS: list[tuple[str, str, str, str]] = [
    # (phrase, severity, type, suggestion)
    ("sexual preference", "outdated", "outdated_term", "sexual orientation"),
    ("homosexual lifestyle", "biased", "biased_framing", "being gay"),
    ("transgendered", "outdated", "outdated_term", "transgender"),
    ("sex change", "outdated", "outdated_term", "gender-affirming surgery"),
    ("born a man", "biased", "biased_framing", "assigned male at birth"),
    ("born a woman", "biased", "biased_framing", "assigned female at birth"),
]


class MockLLMProvider:
    """Deterministic, dependency-free analysis provider for dev/tests."""

    async def analyze(
        self,
        text: str,
        language: str = "auto",
        chunks: Optional[list[str]] = None,
    ) -> tuple[list["Issue"], str, CallMetrics]:
        from app.modules.analysis.router import Issue  # lazy: avoid import cycle

        # Simulate model latency so queue scheduling / fairness is observable.
        delay_ms = settings.MOCK_LLM_DELAY_MS
        if delay_ms:
            await asyncio.sleep(delay_ms / 1000)

        issues: list[Issue] = []
        haystack = text.lower()
        for phrase, severity, type_, suggestion in _MOCK_TERMS:
            start = haystack.find(phrase)
            while start != -1:
                end = start + len(phrase)
                issues.append(
                    Issue(
                        flagged_text=text[start:end],
                        severity=severity,
                        type=type_,
                        description=f"'{text[start:end]}' flagged by the mock provider.",
                        suggestion=suggestion,
                        phrase=text[start:end],
                        start=start,
                        end=end,
                        confidence=1.0,
                    )
                )
                start = haystack.find(phrase, end)

        metrics = CallMetrics(total_sentences=len(issues) or 1)
        metrics.llm_calls = len(issues)
        metrics.llm_successes = len(issues)
        # ponytail: mode stays 'llm' to keep the response Literal; mock is dev-only.
        return issues, "llm", metrics


def get_provider() -> AnalysisProvider:
    """Return the analysis provider selected by ``LLM_PROVIDER`` (default: vllm)."""
    provider = (settings.LLM_PROVIDER or "vllm").lower()
    if provider == "mock":
        logger.info("Analysis provider: MockLLM (LLM_PROVIDER=mock)")
        return MockLLMProvider()
    if provider != "vllm":
        logger.warning("Unknown LLM_PROVIDER=%r — falling back to vllm", provider)
    from app.modules.analysis.hybrid_detector import HybridDetector  # lazy: avoid cycle
    return HybridDetector()


if __name__ == "__main__":
    # ponytail: runnable self-check for the mock seam (no framework).
    import asyncio as _asyncio

    settings.LLM_PROVIDER = "mock"
    settings.MOCK_LLM_DELAY_MS = 0
    prov = get_provider()
    assert isinstance(prov, MockLLMProvider), "mock not selected"
    issues, mode, metrics = _asyncio.run(
        prov.analyze("They asked about my sexual preference and the sex change.")
    )
    assert mode == "llm"
    assert any(i.phrase == "sexual preference" for i in issues), issues
    assert any(i.phrase == "sex change" for i in issues), issues
    assert metrics.llm_calls == len(issues)
    settings.LLM_PROVIDER = "vllm"
    assert type(get_provider()).__name__ == "HybridDetector", "default not vllm"
    print(f"OK — mock found {len(issues)} issue(s); default provider is HybridDetector")
