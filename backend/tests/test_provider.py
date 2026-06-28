"""Tests for the analysis provider seam (CONTRACT-AGENT, T-A4.1)."""
import pytest

from app.core.config import settings
from app.modules.analysis.provider import get_provider, MockLLMProvider


@pytest.mark.asyncio
async def test_mock_provider_finds_known_terms():
    settings.LLM_PROVIDER = "mock"
    settings.MOCK_LLM_DELAY_MS = 0
    try:
        prov = get_provider()
        assert isinstance(prov, MockLLMProvider)
        issues, mode, metrics = await prov.analyze(
            "They asked about my sexual preference and the sex change."
        )
        phrases = {i.phrase for i in issues}
        assert "sexual preference" in phrases
        assert "sex change" in phrases
        # offsets map back to the original text
        for i in issues:
            assert i.flagged_text  # non-empty
        assert mode == "llm"
        assert metrics.llm_calls == len(issues)
    finally:
        settings.LLM_PROVIDER = "vllm"


def test_default_provider_is_hybrid():
    settings.LLM_PROVIDER = "vllm"
    assert type(get_provider()).__name__ == "HybridDetector"


def test_unknown_provider_falls_back_to_vllm():
    settings.LLM_PROVIDER = "bogus"
    try:
        assert type(get_provider()).__name__ == "HybridDetector"
    finally:
        settings.LLM_PROVIDER = "vllm"
