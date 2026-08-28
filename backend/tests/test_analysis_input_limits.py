"""One /analyze request cannot buy unbounded model work.

Regression for the audit finding: `text` declared only min_length, so the sole
ceiling was nginx's 50 MB body limit. Measured before the cap:

    100 KB -> 200 in  0.9s
      1 MB -> 200 in  7.7s
      5 MB -> 200 in 39.5s   (~125,000 sentence-level model calls, one request)

The per-IP rate limit counts requests, not the work inside one, so it did not
close this. The endpoint is reachable without logging in.
"""
import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.modules.analysis.router import AnalysisRequest


def test_text_at_the_cap_is_accepted():
    req = AnalysisRequest(text="a" * settings.ANALYSIS_MAX_TEXT_CHARS)
    assert len(req.text) == settings.ANALYSIS_MAX_TEXT_CHARS


def test_text_over_the_cap_is_rejected():
    with pytest.raises(ValidationError):
        AnalysisRequest(text="a" * (settings.ANALYSIS_MAX_TEXT_CHARS + 1))


def test_cap_clears_the_largest_uploadable_document():
    """Ingestion accepts at most 50 pages; that text must still analyze.

    A 12-page paper is ~430 sentences (see config.py), so 50 pages is roughly
    1,800 sentences -- about 215k characters at ~120 chars each.
    """
    assert settings.ANALYSIS_MAX_TEXT_CHARS >= 2 * 215_000


def test_too_many_chunks_rejected():
    with pytest.raises(ValidationError):
        AnalysisRequest(text="hello", chunks=["x"] * (settings.ANALYSIS_MAX_CHUNKS + 1))


def test_chunks_share_the_text_character_budget():
    """A short text with enormous chunks must not slip past the text cap."""
    oversized = ["b" * 10_000] * 200  # 2M chars across only 200 chunks
    with pytest.raises(ValidationError):
        AnalysisRequest(text="hello", chunks=oversized)


def test_ordinary_chunked_request_still_works():
    req = AnalysisRequest(text="hello world", chunks=["hello", "world"])
    assert req.chunks == ["hello", "world"]
