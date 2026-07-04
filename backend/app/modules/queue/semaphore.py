"""Shared concurrency semaphore for model calls (CONTRACT-SEM, T-B2.4).

Caps concurrent analysis/moderation model calls per process to
``QUEUE_MAX_CONCURRENT`` (match the GPU's --max-num-seqs). Document analysis
(Epic B) and forum moderation (Epic C, T-C2.2) acquire the **same** semaphore, so
moderation never starves the document queue and the model is never oversubscribed.

Acquisition discipline — wrap every model call:

    from app.modules.queue.semaphore import model_call_slot
    async with model_call_slot():
        result = await provider.analyze(...)

# ponytail: per-process asyncio.Semaphore. With --scale worker=N the effective
# bound is N×size — size accordingly. Upgrade to a Redis-based distributed
# semaphore only if a hard *global* cap across replicas is required.
"""
import asyncio
import contextlib
from typing import Optional

from app.core.config import settings
from app.core.telemetry.queue_metrics import record_semaphore_acquire, record_semaphore_release

_semaphore: Optional[asyncio.Semaphore] = None


def get_model_semaphore() -> asyncio.Semaphore:
    """Lazily create the shared semaphore (bound to the running event loop)."""
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(settings.QUEUE_MAX_CONCURRENT)
    return _semaphore


@contextlib.asynccontextmanager
async def model_call_slot():
    """Async context manager guarding one model call. `async with model_call_slot():`

    Wraps the shared semaphore's acquire/release with the in-use gauge
    (T-F2.1) — purely observational, CONTRACT-SEM's acquisition discipline
    (release-on-exception, shared bound) is unchanged.
    """
    async with get_model_semaphore():
        record_semaphore_acquire()
        try:
            yield
        finally:
            record_semaphore_release()


if __name__ == "__main__":
    # ponytail: runnable self-check — concurrency never exceeds the bound.
    settings.QUEUE_MAX_CONCURRENT = 2
    _semaphore = None
    state = {"cur": 0, "peak": 0}

    async def _worker():
        async with model_call_slot():
            state["cur"] += 1
            state["peak"] = max(state["peak"], state["cur"])
            await asyncio.sleep(0.01)
            state["cur"] -= 1

    async def _main():
        await asyncio.gather(*[_worker() for _ in range(10)])

    asyncio.run(_main())
    assert state["peak"] <= 2, state
    print(f"OK — peak concurrency {state['peak']} ≤ bound 2")
