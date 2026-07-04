"""Fair-share dispatcher (T-B2.3) — the OUTER level of the two-level scheduler
and the anti-starvation core (AC-B2).

Weighted-fair-queueing with equal weights = round-robin across clients: each
round services **at most one job per client with pending work**. So a client
that submits 100 docs releases them one-per-round, and a client with a single
doc gets it dispatched in the *first* round it participates in — bounded wait,
independent of other clients' backlog sizes. (Equal-weight today; per-client
weights are a knob — # ponytail: add weights when a real SLA needs them.)

Each round, per client: rescore its queue (scheduler: urgent/SJF/aging), pop the
best job (ZPOPMIN), and submit it to the Arq worker. Empty queues drop out of the
rotation (re-added on the next enqueue).

Ideally run a SINGLE dispatcher instance so the fair ordering is global. It is
started instead from each Arq worker's on_startup (see worker.py._startup) —
so with `--scale worker=M` there are M concurrent loops. That's safe (ZPOPMIN
pops are atomic, Arq dedups deliveries by job_id) but trades away the "exactly
one job per client per round" precision for a "one per client per round, per
loop" approximation. Fine at course-project scale; a single elected-leader
loop is the upgrade if that precision is ever actually load-bearing.
"""
import asyncio
import logging

from app.core.telemetry.propagation import SPAN_QUEUE_DISPATCH, extract_context, inject_traceparent, tracer
from app.modules.queue.scheduling_index import CLIENTS_KEY, client_queue_key, pop_otel_carrier
from app.modules.queue.scheduler import reprioritize_client
from app.modules.queue.worker import enqueue_for_processing

logger = logging.getLogger(__name__)


def _decode(v):
    return v.decode() if isinstance(v, (bytes, bytearray)) else v


async def dispatch_round(redis_client, conn, arq_redis) -> list:
    """One WFQ pass: dispatch the best pending job from each active client.
    Returns the job_ids dispatched. No-op (->[]) without redis."""
    if redis_client is None:
        return []
    dispatched = []
    for raw in await redis_client.smembers(CLIENTS_KEY):
        client_id = _decode(raw)
        # Inner level (T-B2.2): rescore this client's queue by urgent/SJF/aging.
        await reprioritize_client(redis_client, conn, client_id)
        popped = await redis_client.zpopmin(client_queue_key(client_id), 1)
        if not popped:
            await redis_client.srem(CLIENTS_KEY, client_id)  # empty → leave rotation
            continue
        job_id = _decode(popped[0][0])
        # queue_depth is decremented in the worker (queued→running), NOT here:
        # reprioritize_client re-ZADDs any job still PG status='queued', so the
        # dispatcher re-pops an already-dispatched job every round until a worker
        # picks it up — decrementing at pop would double-count under load.
        # T-F1.2 / CONTRACT-OTEL: resume the request's trace (queue.enqueue)
        # for this round's dispatch span, then re-inject a fresh carrier so
        # the Arq job (queue.job) becomes a child of THIS span, not a jump
        # straight back to the original request.
        enqueue_otel = await pop_otel_carrier(redis_client, job_id)
        with tracer.start_as_current_span(SPAN_QUEUE_DISPATCH, context=extract_context(enqueue_otel)):
            await enqueue_for_processing(arq_redis, job_id, otel=inject_traceparent())
        dispatched.append(job_id)
    return dispatched


async def run_dispatcher(redis_client, pool, arq_redis, interval: float = 0.5) -> None:
    """Continuously dispatch in rounds. Run ONE instance to keep ordering fair."""
    logger.info("Dispatcher started (interval=%.2fs)", interval)
    while True:
        try:
            async with pool.acquire() as conn:
                await dispatch_round(redis_client, conn, arq_redis)
        except Exception:
            logger.exception("dispatch round failed; continuing")
        await asyncio.sleep(interval)
