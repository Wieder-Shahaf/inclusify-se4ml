"""Stress harness for the document queue (T-B3.1) — the mandatory Epic B proof.

Submits ≥50 documents across many concurrent clients at
``POST /api/v1/ingestion/upload/batch`` (LLM_PROVIDER=mock, MOCK_LLM_DELAY_MS>0,
see T-B3.2) and asserts, as hard checks (nonzero exit on failure):

    (a) no starvation      — AC-B2: a 2-doc client is not stuck behind a
                              40-doc client's backlog: its max wait stays under
                              a bound, and it drains while most of the heavy
                              backlog is still pending.
    (b) urgent-first       — AC-B1: an urgent doc is dispatched ahead of ALL
                              of its client's already-queued non-urgent
                              siblings (asserted on the recorded WFQ dispatch
                              order — deterministic, no timing jitter).
    (c) throughput scales  — AC-B3: run this script twice (once per worker
                              count) and pass --baseline-throughput from run 1
                              into run 2; asserts a measurable improvement.
    (d) all jobs complete  — none left queued/running past a deadline, none
                              failed.

Two ways to run this file, matching "locust --headless or an equivalent
scripted runner" (T-B3.1 brief):

  1. The CI-gating scripted runner (this is what asserts a/b/c/d):
         cd backend
         python loadtests/locustfile_queue_stress.py --label worker=1
         python loadtests/locustfile_queue_stress.py --label worker=2 \\
             --baseline-throughput <value printed by run 1>
     Point --host at wherever the stack is reachable (default: the nginx
     edge at http://localhost, matching CONTRACT-TOPO) and --pg-*/--redis-url
     at the published Postgres/Redis ports — this process runs on the host,
     outside the docker-compose network.

  2. The interactive/manual Locust swarm (QueueStressUser below), for eyeballing
     the endpoint under generic concurrent load via the Locust web UI or CLI:
         locust -f loadtests/locustfile_queue_stress.py --host=http://localhost

# ponytail/BUG #1 (found, not fixed — out of scope for T-B3.1, "own
# loadtests/** only"): nothing in the shipped app ever calls run_dispatcher().
# It's not started in main.py's lifespan, not in worker.py's WorkerSettings,
# and there is no separate "dispatcher" service in docker-compose.yml. Without
# some process running that loop, jobs enqueued by /upload/batch sit in Redis's
# scheduling index and Postgres (status='queued') forever — they never reach
# Arq. Until that's wired up for real, this harness runs the ONE global
# dispatcher instance itself for the test's duration (`_dispatcher_pump`),
# looping the real dispatch_round()/scheduler code — not a reimplementation —
# so the assertions below exercise the actual algorithm.
#
# ponytail/BUG #2 (found, not fixed — same scope reason): dispatch_round
# re-dispatches in-flight jobs. A popped job's PG status stays 'queued' until
# the worker picks it up, so the next round's reprioritize_client() ZADDs it
# right back and ZPOPMIN pops it again; enqueue_for_processing() gives Arq a
# random job id each time, so nothing dedups. Under load this floods Arq with
# duplicates of the head job (observed: ~20 no-op copies per real job,
# serializing dispatch to ~2 s/job), and two duplicates picked up in the same
# Arq poll batch can BOTH pass the terminal-status check and run the analysis
# twice (duplicate runs/findings/notifications). Root fix belongs in app code
# (e.g. pass _job_id=str(job_id) so Arq dedups natively). The harness sidesteps
# it with _DedupArq below so the assertions measure scheduling, not the bug.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import sys
import time
from dataclasses import dataclass, field

import aiohttp
import asyncpg
import redis.asyncio as aioredis
from arq import create_pool as arq_create_pool
from arq.connections import RedisSettings

# `app.*` imports (dispatch_round — the real fairness code under test) resolve
# when this file is run from `backend/` (matches every other command in this
# repo: uvicorn, pytest, ruff, arq).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.modules.queue.dispatcher import dispatch_round  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("queue_stress")

# Our pump's cadence. Faster than run_dispatcher's 0.5s default so the test's
# wall time is dominated by worker capacity (what AC-B3 measures), not by
# dispatch pacing; WFQ ordering — what a/b assert — is interval-independent.
DISPATCH_INTERVAL = 0.1
ARQ_POLL_DELAY = 0.5     # arq Worker default poll_delay; factors into wait bounds
POLL_INTERVAL = 0.25     # how often we re-check job status in Postgres


def _synthetic_doc(client_id: str, idx: int) -> bytes:
    return (
        f"Stress-test document {client_id}-{idx}. Lorem ipsum dolor sit amet, "
        "consectetur adipiscing elit, used only to give the queue something "
        "non-empty to parse and analyze."
    ).encode("utf-8")


async def submit_batch(
    session: aiohttp.ClientSession, host: str, client_id: str, count: int, urgent: bool
) -> list[str]:
    """POST one multipart batch of `count` synthetic .txt docs; returns job_ids.

    .txt is a Docling passthrough (see ingestion/service.py) — fast and
    deterministic, keeping test wall-time dominated by queue behavior rather
    than document parsing.
    """
    data = aiohttp.FormData()
    for i in range(count):
        data.add_field(
            "files",
            _synthetic_doc(client_id, i),
            filename=f"{client_id}-{i}.txt",
            content_type="text/plain",
        )
    data.add_field("client_id", client_id)
    data.add_field("urgent", "true" if urgent else "false")
    async with session.post(f"{host}/api/v1/ingestion/upload/batch", data=data) as resp:
        body = await resp.json()
        if resp.status != 200:
            raise RuntimeError(f"batch submit failed for client={client_id}: {resp.status} {body}")
    return [j["job_id"] for j in body["jobs"]]


@dataclass
class Scenario:
    """job_ids grouped by role, so the assertions below can name exactly who
    is being checked for what (AC-B2 skew, AC-B1 urgent-first)."""

    heavy_job_ids: list[str]
    light_job_ids: list[str]
    urgent_sibling_job_ids: list[str]
    urgent_job_id: str
    filler_job_ids: list[str] = field(default_factory=list)

    @property
    def all_job_ids(self) -> list[str]:
        return [
            *self.heavy_job_ids,
            *self.light_job_ids,
            *self.urgent_sibling_job_ids,
            self.urgent_job_id,
            *self.filler_job_ids,
        ]


async def submit_scenario(session: aiohttp.ClientSession, host: str, cfg: argparse.Namespace) -> Scenario:
    """Fire every client's batch concurrently (many concurrent clients hitting
    the endpoint at once). The dispatcher pump is NOT running yet during this
    phase, so every job lands in 'queued' before any dispatch decision is
    made — this removes submission-order races from the fairness assertions
    below; what's tested is the scheduler's ordering policy, not luck.
    """
    # Unique per-run client ids so a rerun (or an aborted previous run's
    # leftover queued jobs) can't contaminate this run's dispatch order.
    nonce = f"{int(time.time()):x}"
    heavy_fut = submit_batch(session, host, f"heavy-client-{nonce}", cfg.heavy_docs, False)
    light_fut = submit_batch(session, host, f"light-client-{nonce}", cfg.light_docs, False)
    urgent_siblings_fut = submit_batch(session, host, f"urgent-test-client-{nonce}", cfg.urgent_sibling_docs, False)
    filler_futs = [
        submit_batch(session, host, f"filler-client-{i}-{nonce}", cfg.filler_docs, False)
        for i in range(cfg.filler_clients)
    ]
    heavy_ids, light_ids, urgent_sibling_ids, filler_id_lists = await asyncio.gather(
        heavy_fut, light_fut, urgent_siblings_fut, asyncio.gather(*filler_futs)
    )
    # Same client, second request — urgent=True. Submitted AFTER its 8 queued
    # siblings, so beating them is purely the scheduler's urgent tier at work.
    urgent_ids = await submit_batch(session, host, f"urgent-test-client-{nonce}", 1, True)

    filler_ids = [jid for batch in filler_id_lists for jid in batch]
    return Scenario(heavy_ids, light_ids, urgent_sibling_ids, urgent_ids[0], filler_ids)


class _DedupArq:
    """Submit each job_id to Arq at most once — the harness-side workaround for
    BUG #2 (see module docstring). Handed to dispatch_round in place of the raw
    arq pool; first-dispatch order (what a/b assert) is unchanged."""

    def __init__(self, arq_redis):
        self._arq = arq_redis
        self.seen: set[str] = set()

    async def enqueue_job(self, fn: str, job_id, *args, **kwargs):
        if str(job_id) in self.seen:
            return None
        self.seen.add(str(job_id))
        return await self._arq.enqueue_job(fn, job_id, *args, **kwargs)


async def _dispatcher_pump(pg_pool, redis_client, arq_redis, dispatch_log: list[str]) -> None:
    """The run_dispatcher() loop, inlined so each round's dispatch order is
    recorded — urgent-first (b) is asserted on the scheduler's actual decision
    sequence, not on finish timestamps that jitter with arq's poll batching.
    Runs the REAL dispatch_round (WFQ + urgent/SJF/aging rescoring)."""
    dedup = _DedupArq(arq_redis)
    while True:
        try:
            async with pg_pool.acquire() as conn:
                dispatch_log.extend(await dispatch_round(redis_client, conn, dedup))
        except Exception:
            logger.exception("dispatch round failed; continuing")
        await asyncio.sleep(DISPATCH_INTERVAL)


async def wait_for_jobs(
    pg_pool: asyncpg.Pool, job_ids: list[str], timeout_s: float
) -> tuple[dict[str, asyncpg.Record], set[str]]:
    """Poll analysis_jobs until every job_id is terminal (done/failed) or the
    deadline passes. Returns (terminal rows by job_id, still-pending ids)."""
    deadline = time.monotonic() + timeout_s
    pending = set(job_ids)
    results: dict[str, asyncpg.Record] = {}
    async with pg_pool.acquire() as conn:
        while pending and time.monotonic() < deadline:
            rows = await conn.fetch(
                "SELECT job_id, client_id, urgent, status, submitted_at, finished_at "
                "FROM analysis_jobs WHERE job_id = ANY($1::uuid[])",
                list(pending),
            )
            for r in rows:
                if r["status"] in ("done", "failed"):
                    results[str(r["job_id"])] = r
                    pending.discard(str(r["job_id"]))
            if pending:
                await asyncio.sleep(POLL_INTERVAL)
    return results, pending


def _build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default=os.environ.get("LOADTEST_HOST", "http://localhost"),
                   help="API base URL (nginx edge by default; use :8000 for a directly-run backend).")
    p.add_argument("--pg-host", default=os.environ.get("PGHOST", "localhost"))
    p.add_argument("--pg-port", type=int, default=int(os.environ.get("PGPORT", "5432")))
    p.add_argument("--pg-database", default=os.environ.get("PGDATABASE", "inclusify"))
    p.add_argument("--pg-user", default=os.environ.get("PGUSER", "postgres"))
    p.add_argument("--pg-password", default=os.environ.get("PGPASSWORD", "devpassword"))
    p.add_argument("--redis-url", default=os.environ.get("REDIS_URL", "redis://localhost:6379"))
    p.add_argument("--heavy-docs", type=int, default=40, help="AC-B2: the big backlog client.")
    p.add_argument("--light-docs", type=int, default=2, help="AC-B2: the client that must not starve.")
    p.add_argument("--urgent-sibling-docs", type=int, default=8, help="AC-B1: non-urgent siblings submitted first.")
    p.add_argument("--filler-clients", type=int, default=6, help="Extra clients for 'many clients' + volume.")
    p.add_argument("--filler-docs", type=int, default=3, help="Docs per filler client.")
    p.add_argument("--timeout-s", type=float, default=180.0, help="Deadline to wait for every job to finish.")
    p.add_argument("--max-wait-bound-s", type=float, default=None,
                   help="AC-B2 bound on the light client's max wait. Default: derived from "
                        "MOCK_LLM_DELAY_MS with a generous floor.")
    p.add_argument("--baseline-throughput", type=float, default=None,
                   help="AC-B3: docs/sec from a prior run at a different worker count. "
                        "When given, asserts this run beats it by --scaling-margin.")
    p.add_argument("--scaling-margin", type=float, default=1.15,
                   help="AC-B3: required throughput ratio over --baseline-throughput.")
    p.add_argument("--label", default="run", help="Free-text label for the printed result line.")
    return p


def _default_max_wait_bound_s() -> float:
    # Read the same Settings the backend/worker read (env var or backend/.env),
    # so the bound tracks the configured artificial delay automatically.
    from app.core.config import settings

    mock_delay_s = settings.MOCK_LLM_DELAY_MS / 1000
    # 2 dispatch rounds to drain both light-client docs regardless of the
    # heavy client's backlog size, + arq's poll_delay to notice the enqueue,
    # + processing time, + submission-phase and CI-jitter slack. The 15s floor
    # keeps slow CI runners from flaking; the point of the bound is that it is
    # INDEPENDENT of the heavy client's backlog size (AC-B2).
    return max(15.0, 2 * DISPATCH_INTERVAL + 2 * ARQ_POLL_DELAY + 3 * mock_delay_s + 5.0)


async def _connect(args: argparse.Namespace):
    pg_pool = await asyncpg.create_pool(
        host=args.pg_host, port=args.pg_port, database=args.pg_database,
        user=args.pg_user, password=args.pg_password, min_size=2, max_size=10,
    )
    redis_client = aioredis.from_url(args.redis_url)
    arq_redis = await arq_create_pool(RedisSettings.from_dsn(args.redis_url))
    return pg_pool, redis_client, arq_redis


async def main(argv: list[str] | None = None) -> int:
    args = _build_argparser().parse_args(argv)
    if args.max_wait_bound_s is None:
        args.max_wait_bound_s = _default_max_wait_bound_s()

    from app.core.config import settings
    logger.info("Settings (same .env the stack reads): LLM_PROVIDER=%s MOCK_LLM_DELAY_MS=%d",
                settings.LLM_PROVIDER, settings.MOCK_LLM_DELAY_MS)
    if settings.LLM_PROVIDER != "mock" or settings.MOCK_LLM_DELAY_MS <= 0:
        logger.warning("Expected LLM_PROVIDER=mock with MOCK_LLM_DELAY_MS>0 (T-B3.2) — "
                       "without the artificial delay this stress test proves little.")

    total_docs = (
        args.heavy_docs + args.light_docs + args.urgent_sibling_docs + 1
        + args.filler_clients * args.filler_docs
    )
    total_clients = 3 + args.filler_clients

    pg_pool, redis_client, arq_redis = await _connect(args)
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as session:
            t_start = time.monotonic()
            scenario = await submit_scenario(session, args.host, args)
        logger.info("Submitted %d jobs across %d clients", total_docs, total_clients)

        # ponytail/BUG workaround — see module docstring: we ARE the dispatcher
        # for the duration of this run (nothing else runs it).
        dispatch_log: list[str] = []
        pump = asyncio.create_task(_dispatcher_pump(pg_pool, redis_client, arq_redis, dispatch_log))
        try:
            results, pending = await wait_for_jobs(pg_pool, scenario.all_job_ids, timeout_s=args.timeout_s)
        finally:
            pump.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await pump
        t_end = time.monotonic()
    finally:
        await pg_pool.close()
        await redis_client.close()
        await arq_redis.close()

    elapsed = t_end - t_start
    throughput = total_docs / elapsed if elapsed > 0 else float("inf")
    print(f"QUEUE_STRESS_RESULT label={args.label} total_docs={total_docs} "
          f"elapsed_s={elapsed:.2f} throughput_docs_per_s={throughput:.2f}")

    try:
        # (d) all jobs complete — none lost/stuck.
        assert not pending, (
            f"(d) FAILED: {len(pending)}/{len(scenario.all_job_ids)} jobs never reached a terminal "
            f"state within {args.timeout_s}s: {sorted(pending)}"
        )
        failed = [jid for jid, r in results.items() if r["status"] == "failed"]
        assert not failed, f"(d) FAILED: {len(failed)} job(s) finished with status=failed: {failed}"

        # (a) no starvation (AC-B2): light client (few docs) vs heavy client (many).
        light_rows = [results[j] for j in scenario.light_job_ids]
        heavy_rows = [results[j] for j in scenario.heavy_job_ids]
        light_max_wait = max((r["finished_at"] - r["submitted_at"]).total_seconds() for r in light_rows)
        light_max_finished = max(r["finished_at"] for r in light_rows)
        heavy_done_first = sum(1 for r in heavy_rows if r["finished_at"] <= light_max_finished)
        print(f"(a) light client max wait: {light_max_wait:.2f}s (bound {args.max_wait_bound_s:.2f}s); "
              f"heavy jobs finished before light drained: {heavy_done_first}/{len(heavy_rows)}")
        assert light_max_wait <= args.max_wait_bound_s, (
            f"(a) AC-B2 FAILED: light client's max wait {light_max_wait:.2f}s exceeds the "
            f"{args.max_wait_bound_s:.2f}s bound — starved behind heavy client's "
            f"{len(scenario.heavy_job_ids)}-doc backlog"
        )
        # Fair round-robin drains light's 2 docs within the first rounds, while
        # heavy's backlog is mostly still pending. Under an unfair FIFO, 100% of
        # heavy's docs would finish first — 50% is a generous, jitter-proof line.
        assert heavy_done_first <= len(heavy_rows) // 2, (
            f"(a) AC-B2 FAILED: {heavy_done_first}/{len(heavy_rows)} of heavy client's docs "
            "finished before the light client's — light waited behind the bulk of the "
            "heavy backlog; no fair-share round-robin observed"
        )

        # (b) urgent-first (AC-B1): asserted on the recorded WFQ dispatch order —
        # the urgent doc must be dispatched before ALL of its earlier-submitted
        # non-urgent siblings (same client). First occurrence only: the log can
        # contain re-pops of in-flight jobs (BUG #2), which _DedupArq drops.
        order: dict[str, int] = {}
        for i, jid in enumerate(dispatch_log):
            order.setdefault(jid, i)
        missing = [j for j in [scenario.urgent_job_id, *scenario.urgent_sibling_job_ids] if j not in order]
        assert not missing, f"(b) FAILED: {len(missing)} urgent-client job(s) never dispatched: {missing}"
        urgent_pos = order[scenario.urgent_job_id]
        earlier_siblings = [j for j in scenario.urgent_sibling_job_ids if order[j] < urgent_pos]
        assert not earlier_siblings, (
            f"(b) AC-B1 FAILED: {len(earlier_siblings)}/{len(scenario.urgent_sibling_job_ids)} "
            "non-urgent siblings were dispatched before the urgent job that outranks them — "
            "the urgent tier is not jumping the queue"
        )
        print(f"(b) urgent job dispatched first among its client's {1 + len(scenario.urgent_sibling_job_ids)} docs "
              f"(position {urgent_pos} in the global dispatch order)")

        # (c) throughput scales with worker count (AC-B3) — only assertable
        # across a pair of runs; this run reports its number either way.
        if args.baseline_throughput is not None:
            min_required = args.baseline_throughput * args.scaling_margin
            assert throughput > min_required, (
                f"(c) AC-B3 FAILED: throughput {throughput:.2f} docs/s does not beat baseline "
                f"{args.baseline_throughput:.2f} docs/s by the required {args.scaling_margin}x "
                f"margin (needed > {min_required:.2f} docs/s) — scaling workers did not help"
            )
            print(f"(c) AC-B3 OK: {throughput:.2f} docs/s > {min_required:.2f} docs/s "
                  f"({args.scaling_margin}x baseline {args.baseline_throughput:.2f})")
        else:
            print("(c) AC-B3: no --baseline-throughput given — rerun with a different worker "
                  f"count and pass --baseline-throughput {throughput:.2f} to assert scaling.")
    except AssertionError as e:
        logger.error("STRESS TEST FAILED: %s", e)
        return 1

    print("ALL ASSERTIONS PASSED "
          f"(label={args.label} docs={total_docs} elapsed_s={elapsed:.2f} throughput={throughput:.2f}/s)")
    return 0


# --- Interactive/manual Locust swarm (see module docstring, mode 2) ---
# Guarded: `import locust` gevent-monkey-patches the process, which breaks the
# asyncio scripted runner above. When locust loads this file it is already in
# sys.modules; when run as `python loadtests/locustfile_queue_stress.py` it
# isn't, and the class is simply not defined.
if "locust" in sys.modules:
    from locust import HttpUser, between, task

    class QueueStressUser(HttpUser):
        """Generic concurrent client hammering the batch endpoint. Not used by
        the scripted assertions above — for eyeballing the endpoint under load
        via `locust -f loadtests/locustfile_queue_stress.py --host=http://localhost`.
        """
        wait_time = between(1, 2)

        def on_start(self) -> None:
            self.client_id = f"locust-{id(self):x}"
            self._seq = 0

        @task
        def submit_small_batch(self) -> None:
            self._seq += 1
            files = [
                ("files", (f"{self.client_id}-{self._seq}-{i}.txt", _synthetic_doc(self.client_id, i), "text/plain"))
                for i in range(2)
            ]
            data = {"client_id": self.client_id, "urgent": "false"}
            with self.client.post(
                "/api/v1/ingestion/upload/batch", files=files, data=data, catch_response=True
            ) as resp:
                if resp.status_code == 200:
                    resp.success()
                else:
                    resp.failure(f"{resp.status_code}: {resp.text[:200]}")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
