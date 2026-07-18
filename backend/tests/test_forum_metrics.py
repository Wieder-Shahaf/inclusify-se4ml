"""Tests for forum telemetry (T-F2.2, AC-F3 forum half).

Uses a local MeterProvider + InMemoryMetricReader (no global SDK install) and
monkeypatches the forum_metrics module's instruments directly, so this never
touches the process-wide OTel state other tests/modules rely on.
"""
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from app.core.config import settings
from app.core.telemetry import forum_metrics
from app.modules.forum.antispam import check_forum_limits
from app.modules.forum.moderation import ModerationRejected, moderate_or_raise


@pytest.fixture(autouse=True)
def _mock_provider(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(settings, "MOCK_LLM_DELAY_MS", 0)


@pytest.fixture
def metrics_reader(monkeypatch):
    """Swap forum_metrics' instruments for ones backed by a local, in-memory reader."""
    reader = InMemoryMetricReader()
    meter = MeterProvider(metric_readers=[reader]).get_meter("test.forum")

    monkeypatch.setattr(forum_metrics, "_moderation_latency", meter.create_histogram(
        "inclusify_moderation_latency_seconds"))
    monkeypatch.setattr(forum_metrics, "_moderation_blocked_total", meter.create_counter(
        "inclusify_moderation_blocked_total"))
    monkeypatch.setattr(forum_metrics, "_moderation_semaphore_wait_seconds", meter.create_histogram(
        "inclusify_moderation_semaphore_wait_seconds"))
    monkeypatch.setattr(forum_metrics, "_ratelimit_rejected_total", meter.create_counter(
        "inclusify_ratelimit_rejected_total"))
    monkeypatch.setattr(forum_metrics, "_upload_rejected_oversize_total", meter.create_counter(
        "inclusify_upload_rejected_oversize_total"))
    monkeypatch.setattr(forum_metrics, "_forum_actions_total", meter.create_counter(
        "inclusify_forum_actions_total"))
    return reader


def _points(reader, name):
    """Flatten InMemoryMetricReader output to a list of data points for one metric."""
    data = reader.get_metrics_data()
    out = []
    for rm in data.resource_metrics:
        for sm in rm.scope_metrics:
            for metric in sm.metrics:
                if metric.name == name:
                    out.extend(metric.data.data_points)
    return out


class _FakeRedis:
    def __init__(self):
        self.counts, self.ttls = {}, {}

    async def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key, ttl):
        self.ttls[key] = ttl

    async def ttl(self, key):
        return self.ttls.get(key, -1)


def _request(redis_client=None):
    req = MagicMock()
    req.app.state.redis = MagicMock(client=redis_client) if redis_client else None
    return req


# ---------------------------------------------------------------------------
# Moderation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_benign_moderation_records_latency_ok(metrics_reader):
    assert await moderate_or_raise("Excited to share my thesis chapter!") is None

    points = _points(metrics_reader, "inclusify_moderation_latency_seconds")
    assert any(p.attributes.get("outcome") == "ok" and p.count == 1 for p in points), points


@pytest.mark.asyncio
async def test_lexicon_block_records_blocked_and_latency(metrics_reader):
    with pytest.raises(ModerationRejected):
        await moderate_or_raise("go kill yourself, nobody wants you here")

    blocked = _points(metrics_reader, "inclusify_moderation_blocked_total")
    assert any(p.attributes.get("stage") == "lexicon" and p.value == 1 for p in blocked), blocked

    latency = _points(metrics_reader, "inclusify_moderation_latency_seconds")
    assert any(p.attributes.get("outcome") == "blocked_lexicon" and p.count == 1 for p in latency), latency


@pytest.mark.asyncio
async def test_classifier_block_records_blocked_and_latency_and_semaphore_wait(metrics_reader):
    with pytest.raises(ModerationRejected):
        await moderate_or_raise("you people don't belong here")

    blocked = _points(metrics_reader, "inclusify_moderation_blocked_total")
    assert any(p.attributes.get("stage") == "classifier" and p.value == 1 for p in blocked), blocked

    latency = _points(metrics_reader, "inclusify_moderation_latency_seconds")
    assert any(p.attributes.get("outcome") == "blocked_classifier" and p.count == 1 for p in latency), latency

    wait = _points(metrics_reader, "inclusify_moderation_semaphore_wait_seconds")
    assert any(p.count == 1 for p in wait), wait


@pytest.mark.asyncio
async def test_classifier_path_skipped_when_provider_has_no_classify(metrics_reader, monkeypatch):
    # Defensive fallback: a provider without classify (e.g. a future P3 agent)
    # skips the model/semaphore path entirely — no semaphore wait recorded.
    from app.modules.analysis.hybrid_detector import HybridDetector

    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")
    monkeypatch.delattr(HybridDetector, "classify", raising=False)
    assert await moderate_or_raise("Looking forward to the reading group tonight.") is None

    wait = _points(metrics_reader, "inclusify_moderation_semaphore_wait_seconds")
    assert wait == [] or all(p.count == 0 for p in wait)


# ---------------------------------------------------------------------------
# Anti-spam
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_over_limit_records_ratelimit_rejected_post(metrics_reader, monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 1)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 100)
    req = _request(_FakeRedis())
    await check_forum_limits(req, "user1", "post")
    with pytest.raises(HTTPException):
        await check_forum_limits(req, "user1", "post")

    points = _points(metrics_reader, "inclusify_ratelimit_rejected_total")
    assert any(p.attributes.get("scope") == "post" and p.value == 1 for p in points), points


@pytest.mark.asyncio
async def test_burst_trip_records_scope_burst(metrics_reader, monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 100)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 1)
    monkeypatch.setattr(settings, "FORUM_BURST_WINDOW_S", 10)
    req = _request(_FakeRedis())
    await check_forum_limits(req, "user1", "post")
    with pytest.raises(HTTPException):
        await check_forum_limits(req, "user1", "comment")

    points = _points(metrics_reader, "inclusify_ratelimit_rejected_total")
    assert any(p.attributes.get("scope") == "burst" and p.value == 1 for p in points), points
    # Not misattributed to the per-scope check that actually passed.
    assert not any(p.attributes.get("scope") == "comment" for p in points), points


@pytest.mark.asyncio
async def test_oversize_media_records_oversize_counter(metrics_reader):
    req = _request(_FakeRedis())
    with pytest.raises(HTTPException) as exc:
        await check_forum_limits(req, "user1", "post", media_size=settings.FORUM_MEDIA_MAX_BYTES + 1)
    assert exc.value.status_code == 413

    points = _points(metrics_reader, "inclusify_upload_rejected_oversize_total")
    assert any(p.attributes.get("scope") == "post" and p.value == 1 for p in points), points


# ---------------------------------------------------------------------------
# Forum activity (live-demo engagement counter, T-F3.1)
# ---------------------------------------------------------------------------


def test_forum_action_counts_by_action(metrics_reader):
    forum_metrics.record_forum_action("post")
    forum_metrics.record_forum_action("post")
    forum_metrics.record_forum_action("reaction")

    points = _points(metrics_reader, "inclusify_forum_actions_total")
    assert any(p.attributes.get("action") == "post" and p.value == 2 for p in points), points
    assert any(p.attributes.get("action") == "reaction" and p.value == 1 for p in points), points
