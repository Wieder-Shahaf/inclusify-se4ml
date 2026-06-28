"""Intra-client priority scheduler (T-B2.2) — the INNER level of the two-level
queue scheduler. The OUTER fair-share level (across clients) is the dispatcher
(T-B2.3); this module decides order *within* one client's queue.

Form (chosen: single score, stated for the report T-B2.6):

    score = doc_length·W_LEN  −  age_seconds·W_AGE  −  (URGENT_BONUS if urgent)

**LOWER score = dispatched sooner** — matches `ZPOPMIN` on the per-client ZSET
from scheduling_index (and T-B1.1's enqueue, which also scores urgent lower).
Why single-score over explicit tiers: one ZADD + one ZPOPMIN, no secondary
sort, and aging composes cleanly. The three mechanisms:

  - **urgent**: a large negative head-start → effectively a tier (a fresh urgent
    job beats any non-urgent job at realistic wait times).
  - **SJF**: shorter `doc_length` → lower score (length predicts processing time).
  - **aging**: longer wait → lower score → a long/deferred doc is eventually
    promoted past fresh short ones (the standard SJF-starvation fix).

Weights are calibration knobs — tune per real workload; defaults below are scaled
so a ~49 KB length gap is overtaken after ~490 s of extra wait.
"""
import logging

from app.db import repository as repo
from app.modules.queue.scheduling_index import client_queue_key

logger = logging.getLogger(__name__)

URGENT_BONUS = 1000.0   # urgent head-start (units) — >> realistic len/age swings
W_LEN = 0.001           # per char: 50k chars → +50 (later)
W_AGE = 0.1             # per second: 100 s wait → −10 (sooner)


def score(urgent: bool, doc_length: int, age_seconds: float) -> float:
    """Dispatch score; LOWER = dispatched sooner. See the module docstring."""
    base = -URGENT_BONUS if urgent else 0.0
    return base + doc_length * W_LEN - age_seconds * W_AGE


async def reprioritize_client(redis_client, conn, client_id: str) -> int:
    """Recompute scores for a client's queued jobs and update its ZSET so the
    dispatcher's ZPOPMIN reflects current urgent/SJF/aging. Returns the number
    of jobs rescored. No-op without redis (PG stays the source of truth)."""
    if redis_client is None:
        return 0
    jobs = await repo.list_queued_jobs(conn, client_id)
    if not jobs:
        return 0
    mapping = {
        str(j["job_id"]): score(j["urgent"], j["doc_length"], float(j["age_seconds"]))
        for j in jobs
    }
    await redis_client.zadd(client_queue_key(client_id), mapping)
    return len(mapping)


if __name__ == "__main__":
    # ponytail: runnable self-check for the priority model.
    assert score(True, 1000, 0) < score(False, 1000, 0), "urgent must precede normal"
    assert score(False, 1000, 0) < score(False, 50000, 0), "SJF: shorter first"
    assert score(False, 50000, 600) < score(False, 1000, 0), "aging must promote a long, old job"
    assert score(True, 1000, 0) < score(False, 1000, 3600), "urgent tier holds at realistic waits"
    print("OK — urgent-tier + SJF + aging order as intended")
