"""Tests for the intra-client priority scheduler (T-B2.2, AC-B1)."""
import pytest
from unittest.mock import AsyncMock

from app.modules.queue import scheduler
from app.modules.queue.scheduler import score, reprioritize_client
from app.modules.queue.scheduling_index import client_queue_key


# --- AC-B1: urgent-tier + SJF + aging ---

def test_urgent_precedes_non_urgent():
    assert score(True, 1000, 0) < score(False, 1000, 0)


def test_shortest_job_first():
    # same urgency + age → shorter doc_length dispatched sooner (lower score)
    assert score(False, 1000, 0) < score(False, 50_000, 0)


def test_aging_promotes_a_long_starved_job():
    # a long doc that has waited long enough overtakes a fresh short doc
    fresh_short = score(False, 1000, 0)
    old_long = score(False, 50_000, 600)
    assert old_long < fresh_short


def test_urgent_tier_holds_at_realistic_waits():
    # a fresh urgent job still beats a non-urgent one aged an hour
    assert score(True, 1000, 0) < score(False, 1000, 3600)


def test_aging_can_eventually_cross_tiers():
    # extreme starvation: aging is unbounded so a very old normal job can
    # eventually overtake a fresh urgent one (anti-starvation > strict tier)
    assert score(False, 1000, 100_000) < score(True, 1000, 0)


# --- reprioritize_client applies the model to the ZSET ---

@pytest.mark.asyncio
async def test_reprioritize_client_rescore(monkeypatch):
    rows = [
        {"job_id": "j1", "urgent": False, "doc_length": 1000, "age_seconds": 0.0},
        {"job_id": "j2", "urgent": True, "doc_length": 1000, "age_seconds": 0.0},
    ]
    monkeypatch.setattr("app.db.repository.list_queued_jobs", AsyncMock(return_value=rows))
    redis = AsyncMock()
    redis.zadd = AsyncMock()

    n = await reprioritize_client(redis, conn=object(), client_id="alice")

    assert n == 2
    key, mapping = redis.zadd.await_args.args
    assert key == client_queue_key("alice")
    assert mapping["j2"] < mapping["j1"]  # urgent scored sooner
    assert mapping["j1"] == score(False, 1000, 0.0)


@pytest.mark.asyncio
async def test_reprioritize_noop_without_redis():
    assert await reprioritize_client(None, conn=object(), client_id="alice") == 0


@pytest.mark.asyncio
async def test_reprioritize_empty_queue(monkeypatch):
    monkeypatch.setattr("app.db.repository.list_queued_jobs", AsyncMock(return_value=[]))
    redis = AsyncMock()
    assert await reprioritize_client(redis, conn=object(), client_id="alice") == 0
    redis.zadd.assert_not_awaited()


def test_weights_are_tunable_knobs():
    # documented calibration knobs exist (T-B2.6 references them)
    assert scheduler.URGENT_BONUS > 0 and scheduler.W_LEN > 0 and scheduler.W_AGE > 0
