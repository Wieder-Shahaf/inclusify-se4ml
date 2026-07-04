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

Also owns one extra transport-only key (T-F1.2, CONTRACT-OTEL): the request's
traceparent, stashed per job_id so the dispatcher can resume the same trace
when it hands the job to Arq (see queue.enqueue / queue.dispatch spans in
app/core/telemetry/propagation.py). Never written to Postgres — it's disposable
routing metadata, not job state.
"""
import json
from typing import Optional

CLIENTS_KEY = "queue:clients"

# Urgent jobs sort ahead of normal ones by this score offset; the scheduler
# refines ordering (SJF/aging) later. ponytail: blunt tier, real policy in T-B2.2.
URGENT_OFFSET = 10_000_000_000

# TTL for the stashed traceparent — comfortably longer than any realistic
# dispatch delay (dispatch rounds run every 0.5s); just a safety net against
# an unbounded backlog leaving the key around forever.
_OTEL_CARRIER_TTL_S = 3600


def client_queue_key(client_id: str) -> str:
    return f"queue:client:{client_id}"


def _job_otel_key(job_id) -> str:
    return f"queue:job:{job_id}:otel"


async def enqueue_job(
    redis_client, job_id, client_id: str, submitted_epoch: float,
    urgent: bool = False, otel: Optional[dict] = None,
) -> None:
    """Add a queued job to the Redis scheduling index. No-op if Redis is absent.

    otel: the traceparent carrier captured at the request site (T-F1.2) —
    stashed so pop_otel_carrier() can hand it to the dispatcher later.
    """
    if redis_client is None:
        return
    score = submitted_epoch - (URGENT_OFFSET if urgent else 0)
    await redis_client.zadd(client_queue_key(client_id), {str(job_id): score})
    await redis_client.sadd(CLIENTS_KEY, client_id)
    if otel:
        # Best-effort: telemetry plumbing must never break a real enqueue —
        # a redis stand-in without .set (or a real Redis blip) just means the
        # dispatcher's later pop_otel_carrier() finds nothing and no-ops.
        try:
            await redis_client.set(_job_otel_key(job_id), json.dumps(otel), ex=_OTEL_CARRIER_TTL_S)
        except Exception:
            pass


async def pop_otel_carrier(redis_client, job_id) -> dict:
    """Read + delete the traceparent stashed by enqueue_job(). Returns {} if
    absent (redis down, no .get support, or the job predates telemetry) —
    extract_context({}) treats that as a safe no-op, not an error."""
    if redis_client is None:
        return {}
    try:
        raw = await redis_client.get(_job_otel_key(job_id))
        if raw is None:
            return {}
        await redis_client.delete(_job_otel_key(job_id))
        return json.loads(raw)
    except Exception:
        return {}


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
