"""Which worker replicas are alive, and which are past their Docling warm-up.

Its own module, with no imports beyond the standard library, because the
consumers do not share a dependency set. worker.py runs inside the backend image
where everything is installed; the queue-stress harness runs on a bare CI runner
with four packages. Putting this in worker.py made the harness import
blob_storage and therefore the Azure SDK, which is not installed there.

TWO sets, because "is the queue ready" needs a denominator. `seen` is joined the
moment a replica starts, before it warms; `warm` only once it has. A reader that
knows both can tell a warm fleet from one where a single replica happens to be
warm and the rest are still loading models — precisely what `--scale worker=N`
produces, and what inflated the stress bounds. Requiring warm == seen needs no
caller to declare the replica count, so it cannot be told the wrong one.
"""
import os
import socket

WORKER_SEEN_ZSET = "inclusify:workers:seen"
WORKER_WARM_ZSET = "inclusify:workers:warm"
WORKER_WARM_HEARTBEAT_S = 3
# A reader counts members beaten within this window. Three intervals rides out a
# missed beat under load without declaring a live worker gone.
#
# This window IS the detection lag, and no heartbeat scheme can make it zero: a
# replica killed outright (SIGKILL, OOM) runs no shutdown, so its entries stay
# fresh until they age out, and for that long a dead worker still reads as warm.
# The beat is short to bound it; at 10s the window was long enough to matter.
WORKER_WARM_STALE_AFTER_S = WORKER_WARM_HEARTBEAT_S * 3


def worker_id() -> str:
    """Stable per-replica id: two replicas never share it, and a restart reuses
    it — which is why publish_presence must retract warmth when declaring cold."""
    return f"{socket.gethostname()}:{os.getpid()}"


async def publish_presence(redis, warm: bool) -> None:
    """Refresh this replica's membership, scored by the Redis server's clock.

    Container clocks are not comparable; the harness already learned that for its
    urgent-tier cutoff. One server clock keeps the freshness window honest.
    """
    secs, micros = await redis.time()
    now = secs + micros / 1_000_000
    await redis.zadd(WORKER_SEEN_ZSET, {worker_id(): now})
    if warm:
        await redis.zadd(WORKER_WARM_ZSET, {worker_id(): now})
    else:
        # Retract, don't merely decline to assert. A containerised worker
        # restarts as PID 1 on the same hostname, so it comes back under the
        # SAME id — and a crash (SIGKILL, OOM) runs no shutdown to deregister
        # it. Its warm entry from the previous life would still be inside the
        # freshness window, so a cold replica would read as warm and a gate
        # would open against a fleet that is still loading models.
        await redis.zrem(WORKER_WARM_ZSET, worker_id())


async def deregister(redis) -> None:
    """Leave both sets immediately rather than waiting to decay out of them."""
    await redis.zrem(WORKER_SEEN_ZSET, worker_id())
    await redis.zrem(WORKER_WARM_ZSET, worker_id())


async def count_workers(redis) -> tuple[int, int]:
    """(seen, warm) inside the freshness window. Prunes what has decayed out."""
    secs, micros = await redis.time()
    lo = f"({secs + micros / 1_000_000 - WORKER_WARM_STALE_AFTER_S}"
    for key in (WORKER_SEEN_ZSET, WORKER_WARM_ZSET):
        await redis.zremrangebyscore(key, "-inf", lo)
    return (
        await redis.zcount(WORKER_SEEN_ZSET, lo, "+inf"),
        await redis.zcount(WORKER_WARM_ZSET, lo, "+inf"),
    )
