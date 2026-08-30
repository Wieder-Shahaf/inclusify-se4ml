"""Arq worker for the document queue (T-B2.1).

Adopts Arq (async, Redis-backed) — a proven broker, per the brief ("don't
reinvent the wheel"). This is the worker SKELETON + job lifecycle only:
``queued → running → done|failed``, idempotent and durable (Arq persists the job
in Redis, so a worker restart re-delivers in-flight work).

Out of scope (clear seams left in process_job): scheduling/fairness
(T-B2.2/T-B2.3), the concurrency semaphore (T-B2.4), the audit call (T-B2.5).
The dispatch LOOP that drives that scheduling is started below, in
on_startup — a worker replica existing is the precondition for jobs needing
dispatching, so this is its natural home (see _startup).

Run:  arq app.modules.queue.worker.WorkerSettings
"""
import asyncio
import contextlib
import logging
from typing import Optional

from arq import create_pool, cron
from arq.connections import RedisSettings

from app.core import blob_storage
from app.core.config import settings
from app.core.logging_config import bind_log_context, clear_log_context, configure_logging
from app.core.telemetry import setup_telemetry
from app.core.telemetry.propagation import SPAN_QUEUE_JOB, extract_context, tracer
from app.core.telemetry.queue_metrics import record_dispatch
from app.db import repository as repo
from app.db.connection import create_pool as create_db_pool
from app.modules.queue.tasks import process_analysis

logger = logging.getLogger(__name__)

from app.modules.queue.presence import (  # noqa: E402  (kept beside its users)
    WORKER_WARM_HEARTBEAT_S,
    deregister,
    publish_presence,
)


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.REDIS_URL)


async def process_job(ctx, job_id, otel: Optional[dict] = None) -> str:
    """Run one job through its lifecycle. Idempotent: re-running a terminal job
    (e.g. after a worker restart re-delivers it) is a no-op.

    otel: the traceparent carrier stashed at dispatch time (T-F1.2,
    CONTRACT-OTEL) — starting this span under extract_context(otel) makes it a
    CHILD of the request/dispatch spans instead of an orphaned trace root.
    """
    with tracer.start_as_current_span(SPAN_QUEUE_JOB, context=extract_context(otel or {})):
        pool = ctx["db_pool"]
        job_id = str(job_id)
        # Fresh log context per job (arq runs each job in its own task, but be
        # explicit) so every line below carries this job_id in the Logs dashboard.
        clear_log_context()
        bind_log_context(job_id=job_id)
        async with pool.acquire() as conn:
            job = await repo.get_job(conn, job_id)
            if job is None:
                logger.warning("process_job: job %s not found", job_id)
                return "missing"
            if job["status"] in ("done", "failed", "cancelled"):
                return job["status"]  # idempotent — already terminal (cancelled jobs bail here even if dispatched)

            if job["status"] == "queued":
                # queue_depth −1: the job leaves the backlog exactly once, here,
                # when it first transitions queued→running. On a crash-redelivery
                # the status is already 'running' → skip (it was counted already).
                record_dispatch()
            await repo.set_job_status(conn, job_id, "running")
            try:
                # T-B2.5: analyze via the provider, persist the run, notify the owner.
                # ctx["redis"] is Arq's redis pool (a redis client) — used for the
                # cross-replica report_ready publish.
                run_id = await process_analysis(conn, job, redis_client=ctx.get("redis"))
                # A cancel can land WHILE we were running (the terminal-status
                # guard above only catches cancels before pickup). Re-check before
                # finalizing: if cancelled meanwhile, discard the produced run and
                # leave the job cancelled instead of resurrecting it to 'done'.
                fresh = await repo.get_job(conn, job_id)
                if fresh and fresh["status"] == "cancelled":
                    await repo.delete_run(conn, run_id)
                    logger.info("process_job: job %s cancelled during run — result discarded", job_id)
                    return "cancelled"
                await repo.set_job_status(conn, job_id, "done", run_id=run_id)
                logger.info("process_job: job %s done (run %s)", job_id, run_id)
                return "done"
            except Exception as e:
                await repo.set_job_status(conn, job_id, "failed", error_message=str(e))
                logger.error("process_job: job %s failed: %s", job_id, e)
                raise


async def purge_cancelled_jobs(ctx) -> int:
    """Cron: hard-delete documents cancelled >24h ago and not resumed (the grace
    window from the cancel-confirm dialog), then remove their now-orphaned blob
    text/files. Runs hourly; idempotent no-op when nothing is due. Returns the
    number of documents reclaimed."""
    pool = ctx["db_pool"]
    async with pool.acquire() as conn:
        deleted, orphan_refs = await repo.purge_cancelled(conn)
    # DB rows are gone; drop the storage they exclusively referenced. blob_storage
    # .delete is a no-op if the blob is already gone, so this is safe to re-run.
    for ref in orphan_refs:
        await blob_storage.delete(ref)
    if deleted:
        logger.info(
            "purge_cancelled_jobs: reclaimed %d cancelled document(s) + %d blob(s) past 24h",
            deleted, len(orphan_refs),
        )
    return deleted


async def enqueue_for_processing(arq_redis, job_id, otel: Optional[dict] = None) -> None:
    """Submit a job to the Arq queue. The dispatcher (T-B2.3) calls this after
    picking the next job per fairness/priority — the worker's intake seam.

    otel: traceparent carrier (T-F1.2, CONTRACT-OTEL) forwarded as an arq
    kwarg so process_job can resume the same trace — NOT persisted to
    Postgres, this is transport-only and disposable.

    _job_id=job_id makes this idempotent: a job stays PG status='queued' until
    the worker actually picks it up, so reprioritize_client() can re-ZADD (and
    a later dispatch_round() re-pop) the same job while it's still in flight.
    A random Arq id would deliver it twice; a deterministic one makes Arq
    itself no-op the resubmit (it checks the job/result key before enqueueing).
    Each job_id is a fresh UUID enqueued exactly once in its real lifetime, so
    this never blocks a legitimate run — it only absorbs the race above.
    """
    await arq_redis.enqueue_job(
        "process_job", str(job_id), otel=otel or {}, _job_id=str(job_id)
    )


async def get_arq_pool():
    """Open an Arq Redis pool (for the dispatcher / API to enqueue jobs)."""
    return await create_pool(_redis_settings())


async def _startup(ctx):
    # Re-assert structured logging AFTER arq installed its own handlers at CLI
    # start, so worker lines match the API's JSON format in the Logs dashboard.
    configure_logging("inclusify-worker")

    # Bootstrap OpenTelemetry for this worker process (T-F1.2) — no-op unless
    # OTEL_EXPORTER_OTLP_ENDPOINT is set. No `app` to instrument (Arq isn't
    # FastAPI); asyncpg/redis/httpx auto-instrumentation still applies.
    setup_telemetry("inclusify-worker")

    ctx["db_pool"] = await create_db_pool()

    # Extraction runs HERE, not in the API process, so the worker needs its own
    # Docling warm-up (main.py's lifespan only covers the backend). Without it
    # the first job paid model download + init (~14s observed) out of its own
    # job_timeout budget, and a slow HF Hub could fail it outright.
    # Lazy import: keeps Docling out of the worker's import path (see tasks.py).
    # Join `seen` and start beating BEFORE warming: a reader has to be able to
    # see that this replica exists and is not yet warm, or "warm == seen" would
    # read true simply because a cold replica had not announced itself.
    state = ctx["presence_state"] = {"warm": False}
    try:
        await publish_presence(ctx["redis"], warm=False)
        ctx["presence_task"] = asyncio.create_task(_presence_heartbeat(ctx["redis"], state))
    except Exception as e:
        logger.warning("could not publish worker presence: %s", e)

    try:
        from app.modules.ingestion.service import warm_up_docling
        await warm_up_docling()
    except Exception as e:
        # Deliberately stays out of `warm`. This replica will load the models on
        # its first job, so anything gating on a warm fleet should keep waiting
        # (and fail loudly) rather than measure a worker that is still cold.
        logger.warning("Docling warm-up failed (will retry on first job): %s", e)
    else:
        state["warm"] = True
        with contextlib.suppress(Exception):
            await publish_presence(ctx["redis"], warm=True)

    # Publish that this replica is past its warm-up. Nothing else could tell:
    # a worker has no HTTP surface, so "is the queue actually ready" was only
    # ever answerable by submitting a job and seeing how long it took. The
    # stress harness needs it to know when its timing bounds become meaningful
    # — a job enqueued mid-warm-up waits for the model load, which is boot cost,
    # not unfairness. Best-effort: readiness reporting must never be the thing
    # that stops a worker from working.

    if not settings.FEATURE_QUEUE:
        logger.info("_startup: FEATURE_QUEUE is off — dispatcher not started")
        return

    # Local import: dispatcher.py imports enqueue_for_processing from this
    # module, so a top-level import here would be circular.
    from app.modules.queue.dispatcher import run_dispatcher

    # BUG FIX: run_dispatcher() previously had no caller anywhere (not
    # main.py's lifespan, not here) — jobs sat status='queued' forever. A
    # worker replica existing is exactly the precondition for jobs needing
    # dispatching, so this is the natural single home for the loop.
    # ctx["redis"] is Arq's own connection pool, which IS a full
    # redis.asyncio.Redis client — reused as both the scheduling-index redis
    # client and the arq_redis sink, no extra connection needed.
    # ponytail: with `--scale worker=M` this is M redundant round-robin loops
    # over the same clients (safe — ZPOPMIN pops are atomic and Arq now dedups
    # deliveries by job_id — just less precisely "one job per client per
    # round" than a single global instance). Upgrade to a leader-elected
    # single loop only if dispatch load or fairness precision actually
    # demands it at scale.
    ctx["dispatcher_task"] = asyncio.create_task(
        run_dispatcher(ctx["redis"], ctx["db_pool"], ctx["redis"])
    )


# Which worker replicas are warm RIGHT NOW: a sorted set of replica ids scored
# by their last heartbeat. Deliberately not a single flag — a flag latches. One
# that warmed, set it, then died would keep reporting a warm queue for the whole
# TTL, which is exactly the cold stack the stress harness must not measure
# against; and with `--scale worker=N` one warm replica would speak for N-1 cold
# ones. Scored membership decays instead: a replica that stops beating falls out
# of the freshness window on its own, a restart re-registers under the same id,
# and a caller that cares how MANY are warm can count them.
#
# Scores come from Redis TIME, not the worker's clock: readers live in other
# containers, and comparing two container clocks is how a freshness window turns
# into a coin flip.
async def _presence_heartbeat(redis, state: dict) -> None:
    """Keep this replica inside the freshness window for as long as it lives."""
    while True:
        await asyncio.sleep(WORKER_WARM_HEARTBEAT_S)
        try:
            await publish_presence(redis, warm=state["warm"])
        except Exception as e:  # never let presence reporting kill the worker
            logger.warning("worker presence heartbeat failed: %s", e)


async def _shutdown(ctx):
    hb = ctx.get("presence_task")
    if hb is not None:
        hb.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await hb
    redis = ctx.get("redis")
    if redis is not None:
        with contextlib.suppress(Exception):
            await deregister(redis)

    task = ctx.get("dispatcher_task")
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    pool = ctx.get("db_pool")
    if pool is not None:
        await pool.close()


class WorkerSettings:
    functions = [process_job]
    # Hourly reclaim of documents cancelled >24h ago and not resumed.
    cron_jobs = [cron(purge_cancelled_jobs, minute=0)]
    redis_settings = _redis_settings()
    on_startup = _startup
    on_shutdown = _shutdown
    # Cap concurrent pickups so pending docs stay `queued` (visible in the
    # personal area) instead of all flipping to `running` at once. See
    # QUEUE_WORKER_MAX_JOBS in config.
    max_jobs = settings.QUEUE_WORKER_MAX_JOBS
    # arq's default job_timeout is 300s — a real PDF job is worker-side Docling
    # extraction (~40-70s) + the analysis gather (<= ANALYSIS_TIMEOUT_S, 420s)
    # + the per-finding suggestion tail (<= SUGGESTION_TIMEOUT_S each), which
    # together legitimately exceed it (observed: a 12-page PDF killed at
    # 300.01s mid-suggestion). Genuinely hung jobs still get reaped.
    job_timeout = 900
