"""Tests for the fair-share WFQ dispatcher (T-B2.3, AC-B2)."""
import pytest
from unittest.mock import AsyncMock

from app.modules.queue.dispatcher import dispatch_round
from app.modules.queue.scheduling_index import client_queue_key


class _FakeRedis:
    """In-memory stand-in: SET of clients + per-client ZSETs."""
    def __init__(self):
        self.clients = set()
        self.zsets = {}

    async def smembers(self, key):
        return set(self.clients)

    async def srem(self, key, member):
        self.clients.discard(member)

    async def sadd(self, key, member):
        self.clients.add(member)

    async def zadd(self, key, mapping):
        self.zsets.setdefault(key, {}).update(mapping)

    async def zpopmin(self, key, count=1):
        z = self.zsets.get(key, {})
        if not z:
            return []
        member = min(z, key=lambda m: z[m])
        return [(member, z.pop(member))]


@pytest.fixture(autouse=True)
def _no_rescore(monkeypatch):
    # Keep ZSET scores as set; reprioritize is exercised in test_scheduler.
    monkeypatch.setattr("app.modules.queue.dispatcher.reprioritize_client", AsyncMock(return_value=0))


def _seed(redis, jobs_by_client):
    for cid, jobs in jobs_by_client.items():
        redis.clients.add(cid)
        redis.zsets[client_queue_key(cid)] = dict(jobs)


@pytest.mark.asyncio
async def test_round_services_one_job_per_client():
    redis = _FakeRedis()
    _seed(redis, {"A": {"a1": 1.0}, "B": {"b1": 1.0, "b2": 2.0, "b3": 3.0}})
    arq = AsyncMock()

    dispatched = await dispatch_round(redis, conn=object(), arq_redis=arq)

    assert "a1" in dispatched            # A's only job goes out this round...
    assert len([j for j in dispatched if j.startswith("b")]) == 1  # ...and exactly ONE of B's
    assert arq.enqueue_job.await_count == 2


@pytest.mark.asyncio
async def test_small_client_not_starved_by_large_backlog():
    # AC-B2: A=1 doc, B=100 docs submitted together → A completes in round 1.
    redis = _FakeRedis()
    _seed(redis, {"A": {"a1": 1.0}, "B": {f"b{i}": float(i) for i in range(100)}})
    arq = AsyncMock()

    first_round = await dispatch_round(redis, conn=object(), arq_redis=arq)
    assert "a1" in first_round  # bounded wait: dispatched immediately, not after B's 100

    # B drains one-per-round; A is already done.
    rounds = 1
    while redis.zsets.get(client_queue_key("B")):
        await dispatch_round(redis, conn=object(), arq_redis=arq)
        rounds += 1
    assert rounds == 100  # B's 100 docs take 100 rounds; A never waited on them


@pytest.mark.asyncio
async def test_empty_client_leaves_rotation():
    redis = _FakeRedis()
    redis.clients.add("ghost")            # registered but no jobs
    redis.zsets[client_queue_key("ghost")] = {}
    arq = AsyncMock()

    dispatched = await dispatch_round(redis, conn=object(), arq_redis=arq)

    assert dispatched == []
    assert "ghost" not in redis.clients   # dropped from the WFQ rotation
    arq.enqueue_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_redis_is_noop():
    assert await dispatch_round(None, conn=object(), arq_redis=AsyncMock()) == []
