"""Arq worker for the document queue (T-B2.1).

Adopts Arq (async, Redis-backed) — a proven broker, per the brief ("don't
reinvent the wheel"). This is the worker SKELETON + job lifecycle only:
``queued → running → done|failed``, idempotent and durable (Arq persists the job
in Redis, so a worker restart re-delivers in-flight work).

Out of scope (clear seams left in process_job): scheduling/fairness
(T-B2.2/T-B2.3), the concurrency semaphore (T-B2.4), the audit call (T-B2.5).

Run:  arq app.modules.queue.worker.WorkerSettings
"""
import logging

from arq import create_pool
from arq.connections import RedisSettings

from app.core.config import settings
from app.db import repository as repo
from app.db.connection import create_pool as create_db_pool
from app.modules.queue.tasks import process_analysis

logger = logging.getLogger(__name__)


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.REDIS_URL)


async def process_job(ctx, job_id) -> str:
    """Run one job through its lifecycle. Idempotent: re-running a terminal job
    (e.g. after a worker restart re-delivers it) is a no-op."""
    pool = ctx["db_pool"]
    job_id = str(job_id)
    async with pool.acquire() as conn:
        job = await repo.get_job(conn, job_id)
        if job is None:
            logger.warning("process_job: job %s not found", job_id)
            return "missing"
        if job["status"] in ("done", "failed"):
            return job["status"]  # idempotent — already terminal

        await repo.set_job_status(conn, job_id, "running")
        try:
            # T-B2.5: analyze via the provider, persist the run, notify the owner.
            # ctx["redis"] is Arq's redis pool (a redis client) — used for the
            # cross-replica report_ready publish.
            run_id = await process_analysis(conn, job, redis_client=ctx.get("redis"))
            await repo.set_job_status(conn, job_id, "done", run_id=run_id)
            logger.info("process_job: job %s done (run %s)", job_id, run_id)
            return "done"
        except Exception as e:
            await repo.set_job_status(conn, job_id, "failed", error_message=str(e))
            logger.error("process_job: job %s failed: %s", job_id, e)
            raise


async def enqueue_for_processing(arq_redis, job_id) -> None:
    """Submit a job to the Arq queue. The dispatcher (T-B2.3) calls this after
    picking the next job per fairness/priority — the worker's intake seam."""
    await arq_redis.enqueue_job("process_job", str(job_id))


async def get_arq_pool():
    """Open an Arq Redis pool (for the dispatcher / API to enqueue jobs)."""
    return await create_pool(_redis_settings())


async def _startup(ctx):
    ctx["db_pool"] = await create_db_pool()


async def _shutdown(ctx):
    pool = ctx.get("db_pool")
    if pool is not None:
        await pool.close()


class WorkerSettings:
    functions = [process_job]
    redis_settings = _redis_settings()
    on_startup = _startup
    on_shutdown = _shutdown
