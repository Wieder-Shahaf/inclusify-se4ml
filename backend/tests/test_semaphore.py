"""Tests for the shared model-call semaphore (CONTRACT-SEM, T-B2.4, AC-B3)."""
import asyncio
import pytest

from app.core.config import settings
from app.modules.queue import semaphore
from app.modules.queue.semaphore import get_model_semaphore, model_call_slot


@pytest.fixture(autouse=True)
def _reset_singleton():
    semaphore._semaphore = None
    yield
    semaphore._semaphore = None


def test_semaphore_is_singleton():
    assert get_model_semaphore() is get_model_semaphore()


@pytest.mark.asyncio
async def test_concurrency_never_exceeds_bound(monkeypatch):
    monkeypatch.setattr(settings, "QUEUE_MAX_CONCURRENT", 3)
    semaphore._semaphore = None  # rebuild at the new bound, inside this loop

    state = {"cur": 0, "peak": 0}

    async def worker():
        async with model_call_slot():
            state["cur"] += 1
            state["peak"] = max(state["peak"], state["cur"])
            await asyncio.sleep(0.01)
            state["cur"] -= 1

    await asyncio.gather(*[worker() for _ in range(20)])

    assert state["peak"] <= 3       # never oversubscribed
    assert state["peak"] == 3       # and the bound is actually used under contention


@pytest.mark.asyncio
async def test_slot_releases_on_exception(monkeypatch):
    monkeypatch.setattr(settings, "QUEUE_MAX_CONCURRENT", 1)
    semaphore._semaphore = None

    with pytest.raises(ValueError):
        async with model_call_slot():
            raise ValueError("boom")

    # released → still acquirable (no deadlock)
    async with model_call_slot():
        pass
