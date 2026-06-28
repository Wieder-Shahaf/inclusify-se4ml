"""Redis scheduling index for the document queue (CONTRACT-JOBS, T-B1.1).

Postgres (`analysis_jobs`) is the durable source of truth for job state/results.
Redis holds a *rebuildable* scheduling index the dispatcher reads:

    queue:clients              SET    — active client_ids (WFQ round-robins these)
    queue:client:{client_id}   ZSET   — that client's job_ids, scored for dispatch

Baseline score = submitted-at epoch (FIFO), with urgent jobs offset ahead. The
scheduler (T-B2.2) and fair-share dispatcher (T-B2.3) re-score for SJF + aging;
this module owns only the KEY LAYOUT so they don't redefine it.

Redis is optional — if it's down, the Postgres row is still the source of truth
and the index can be rebuilt from `analysis_jobs WHERE status='queued'`.
# ponytail: no per-job Redis cache; the dispatcher joins PG. Add one when the
# hot scheduling loop measurably needs to avoid the PG read.
"""

CLIENTS_KEY = "queue:clients"

# Urgent jobs sort ahead of normal ones by this score offset; the scheduler
# refines ordering (SJF/aging) later. ponytail: blunt tier, real policy in T-B2.2.
URGENT_OFFSET = 10_000_000_000


def client_queue_key(client_id: str) -> str:
    return f"queue:client:{client_id}"


async def enqueue_job(redis_client, job_id, client_id: str, submitted_epoch: float, urgent: bool = False) -> None:
    """Add a queued job to the Redis scheduling index. No-op if Redis is absent."""
    if redis_client is None:
        return
    score = submitted_epoch - (URGENT_OFFSET if urgent else 0)
    await redis_client.zadd(client_queue_key(client_id), {str(job_id): score})
    await redis_client.sadd(CLIENTS_KEY, client_id)


if __name__ == "__main__":
    # ponytail: runnable self-check with a fake async redis (no server needed).
    import asyncio

    class _FakeRedis:
        def __init__(self):
            self.z, self.s = {}, set()
        async def zadd(self, key, mapping):
            self.z.setdefault(key, {}).update(mapping)
        async def sadd(self, key, member):
            self.s.add(member)

    async def _main():
        r = _FakeRedis()
        await enqueue_job(r, "job-1", "alice", 1000.0, urgent=False)
        await enqueue_job(r, "job-2", "alice", 1000.0, urgent=True)
        assert r.z["queue:client:alice"]["job-1"] == 1000.0
        assert r.z["queue:client:alice"]["job-2"] == 1000.0 - URGENT_OFFSET  # urgent first
        assert "alice" in r.s
        await enqueue_job(None, "job-3", "bob", 1.0)  # no-op, no raise
        print("OK — enqueue_job orders urgent ahead and no-ops without redis")

    asyncio.run(_main())
