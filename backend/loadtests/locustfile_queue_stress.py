"""Stress harness for the document queue (T-B3.1) — the mandatory Epic B proof.

Submits ≥50 documents across many concurrent clients at
``POST /api/v1/ingestion/upload/batch`` (LLM_PROVIDER=mock, MOCK_LLM_DELAY_MS>0,
see T-B3.2) and asserts, as hard checks (nonzero exit on failure):

    (a) no starvation      — AC-B2: a 2-doc client is not stuck behind a
                              40-doc client's backlog: its max wait stays under
                              a bound, and it drains while most of the heavy
                              backlog is still pending.
    (b) urgent-first       — AC-B1: an urgent doc is enqueued to Arq by the
                              dispatcher ahead of ALL of its client's
                              already-queued non-urgent siblings — asserted on
                              each job's Arq `enqueue_time` (millisecond
                              resolution, stamped the instant dispatch_round()
                              submits it; see `_job_enqueue_time`).
    (c) throughput scales  — AC-B3: run this script twice (once per worker
                              count) and pass --baseline-throughput from run 1
                              into run 2; asserts a measurable improvement.
    (d) all jobs complete  — none left queued/running past a deadline, none
                              failed.

This harness only submits jobs and observes — dispatching is done by the
SHIPPED dispatcher, started from every Arq worker replica's on_startup (see
worker.py._startup, PR #16). Earlier revisions ran their own dispatcher loop
here because nothing in the app called run_dispatcher() yet; that gap (and a
duplicate-dispatch bug it exposed) are both fixed on main now, so this exercises
the real production wiring end to end.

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
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import aiohttp
import asyncpg
from arq import create_pool as arq_create_pool
from arq.connections import RedisSettings
from arq.jobs import Job

# `app.*` imports (Settings — for MOCK_LLM_DELAY_MS/LLM_PROVIDER) resolve when
# this file is run from `backend/` (matches every other command in this repo:
# uvicorn, pytest, ruff, arq).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("queue_stress")

# The shipped dispatcher's poll interval (see dispatcher.run_dispatcher's
# default) — used only to size the AC-B2 wait bound below. We don't run a
# dispatch loop ourselves anymore (PR #16 wires it into every worker's
# on_startup instead).
DISPATCH_INTERVAL = 0.5
ARQ_POLL_DELAY = 0.5     # arq Worker default poll_delay; factors into wait bounds
POLL_INTERVAL = 0.25     # how often we re-check job status in Postgres


def _synthetic_doc(client_id: str, idx: int) -> bytes:
    return (
        f"Stress-test document {client_id}-{idx}. Lorem ipsum dolor sit amet, "
        "consectetur adipiscing elit, used only to give the queue something "
        "non-empty to parse and analyze."
    ).encode("utf-8")


async def register_client(session: aiohttp.ClientSession, host: str, label: str) -> str:
    """Register + log in one real account; returns its bearer token.

    Used by --authenticated, where each logical client is a genuine user rather
    than a form label. The server derives the queue partition from the account
    (see ingestion/router.py), so this is the path a real browser takes.
    """
    email = f"stress-{label}-{uuid.uuid4().hex[:8]}@example.com"
    password = "Str0ngPassw0rd!x"
    async with session.post(
        f"{host}/auth/jwt/register", json={"email": email, "password": password}
    ) as resp:
        if resp.status not in (200, 201, 400):
            raise RuntimeError(f"register failed for {label}: {resp.status} {await resp.text()}")
    async with session.post(
        f"{host}/auth/jwt/login", data={"username": email, "password": password}
    ) as resp:
        if resp.status != 200:
            raise RuntimeError(f"login failed for {label}: {resp.status} {await resp.text()}")
        return (await resp.json())["access_token"]


async def submit_batch(
    session: aiohttp.ClientSession, host: str, client_id: str, count: int, urgent: bool,
    token: Optional[str] = None,
) -> list[str]:
    """POST one multipart batch of `count` synthetic .txt docs; returns job_ids.

    .txt is a Docling passthrough (see ingestion/service.py) — fast and
    deterministic, keeping test wall-time dominated by queue behavior rather
    than document parsing.

    With `token`, the batch is submitted the way the web client does: a bearer
    token and NO client_id field, so the server derives the fair-share partition
    from the account. Without one, the legacy guest path sends a client_id label
    (namespaced server-side as guest:<label>).
    """
    data = aiohttp.FormData()
    for i in range(count):
        data.add_field(
            "files",
            _synthetic_doc(client_id, i),
            filename=f"{client_id}-{i}.txt",
            content_type="text/plain",
        )
    if token is None:
        data.add_field("client_id", client_id)
    data.add_field("urgent", "true" if urgent else "false")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with session.post(
        f"{host}/api/v1/ingestion/upload/batch", data=data, headers=headers
    ) as resp:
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
    # Redis-server clock (see submit_scenario) taken right AFTER the urgent
    # submit returns — same clock domain as the dispatcher's enqueue_time, and
    # a safe upper bound on the instant urgent entered the scheduling index.
    # Siblings the dispatcher enqueued at/before this are excluded from AC-B1:
    # urgent wasn't reliably in the index yet, so losing to them isn't a miss.
    urgent_ready_at: datetime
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


async def wait_for_a_warm_worker(arq_redis, timeout_s: float) -> float:
    """Block until a worker replica reports it is past its Docling warm-up.

    The bounds below describe a RUNNING system, not a booting one. A worker
    warms Docling in its own on_startup — model load, plus a Hugging Face fetch
    if the image cache is cold — and a job enqueued during that window waits for
    it. That inflates the AC-B2 wait with one-time boot cost which has nothing
    to do with fairness.

    This used to be masked. The backend awaited its own warm-up inside the
    lifespan, so `/api/v1/config` — the readiness gate CI waits on — could not
    answer until roughly as long as a worker needs for the same work, and the
    harness measured a warm system by coincidence. The backend warms in the
    background now (blocking it made the API 502 every route, /health
    included), so the dependency has to be stated rather than assumed.

    Returns seconds waited, for the run log.
    """
    # presence, not worker: worker pulls in blob_storage and the Azure SDK,
    # which this harness's CI runner does not install.
    from app.modules.queue.presence import count_workers

    t0 = time.monotonic()
    deadline = t0 + timeout_s
    seen = warm = 0
    while time.monotonic() < deadline:
        seen, warm = await count_workers(arq_redis)
        # EVERY live replica, not just one. Jobs are dispatched across the whole
        # fleet, so a single warm worker among N cold ones still leaves most of
        # this run paying model-load time. Comparing warm to seen needs no
        # replica count from the caller, so it cannot be given the wrong one.
        if seen >= 1 and warm == seen:
            elapsed = time.monotonic() - t0
            logger.info("%d/%d worker(s) warm after %.1fs — measuring from here",
                        warm, seen, elapsed)
            return elapsed
        await asyncio.sleep(POLL_INTERVAL)
    raise AssertionError(
        f"only {warm}/{seen} worker(s) warm after {timeout_s:.0f}s — the timing bounds below "
        f"would be measuring a booting stack, not a running one. A replica whose Docling "
        f"warm-up failed stays out of the warm set on purpose; check the worker logs."
    )


async def submit_scenario(
    session: aiohttp.ClientSession, host: str, cfg: argparse.Namespace, arq_redis
) -> Scenario:
    """Fire every client's batch concurrently (many concurrent clients hitting
    the endpoint at once) — the SHIPPED dispatcher (worker.py's on_startup,
    PR #16) is already running continuously in the background while this
    happens, so unlike the old harness-owned pump, dispatch is not something
    we can hold off until submission finishes.

    That matters for the urgent-client sequence below: its non-urgent
    siblings land in the Redis scheduling index (and become dispatchable)
    the moment their batch request completes, so the real dispatcher could
    legitimately pop one before the urgent job (a separate, later request)
    even exists — not a fairness bug, just an ordering fact of life. Two
    mitigations: (1) chain siblings->urgent as its own task instead of
    waiting on the slower heavy/filler batches first, keeping the exposure
    window to a single small round-trip; (2) record `urgent_ready_at` right
    AFTER the urgent submit returns (i.e. once urgent is actually in the
    scheduling index) so the assertion in main() can tell a genuine urgent-tier
    miss apart from a sibling that was dispatched before urgent existed to
    outrank it.
    """
    # Unique per-run client ids so a rerun (or an aborted previous run's
    # leftover queued jobs) can't contaminate this run's dispatch order.
    nonce = f"{int(time.time()):x}"

    # --authenticated: every logical client is a real account, and the batches
    # carry a bearer token with NO client_id field -- exactly what the browser
    # sends. The server derives the fair-share partition from the account, so
    # this exercises AC-B2 across the partitions REAL users actually land in.
    # The default (guest labels) is kept because it needs no auth and is the
    # cheaper CI path.
    labels = ["heavy", "light", "urgent-test"] + [f"filler-{i}" for i in range(cfg.filler_clients)]
    tokens: dict[str, Optional[str]] = {lbl: None for lbl in labels}
    if getattr(cfg, "authenticated", False):
        minted = await asyncio.gather(*[register_client(session, host, lbl) for lbl in labels])
        tokens = dict(zip(labels, minted))
        logger.info("Registered %d real accounts (--authenticated)", len(minted))

    heavy_fut = submit_batch(session, host, f"heavy-client-{nonce}", cfg.heavy_docs, False,
                             token=tokens["heavy"])
    light_fut = submit_batch(session, host, f"light-client-{nonce}", cfg.light_docs, False,
                             token=tokens["light"])
    filler_futs = [
        submit_batch(session, host, f"filler-client-{i}-{nonce}", cfg.filler_docs, False,
                     token=tokens[f"filler-{i}"])
        for i in range(cfg.filler_clients)
    ]

    async def _urgent_client_sequence() -> tuple[list[str], str, datetime]:
        siblings = await submit_batch(
            session, host, f"urgent-test-client-{nonce}", cfg.urgent_sibling_docs, False,
            token=tokens["urgent-test"],
        )
        # Same client, second request — urgent=True. Submitted AFTER its 8
        # queued siblings, so beating them is purely the scheduler's urgent
        # tier at work.
        urgent_ids = await submit_batch(session, host, f"urgent-test-client-{nonce}", 1, True,
                                        token=tokens["urgent-test"])
        # Redis TIME (server clock — the same clock the dispatcher's enqueue_time
        # is stamped from; NOT the host's, which would skew against a container
        # clock) captured AFTER the urgent submit returns, so the cutoff marks
        # the instant urgent is actually in the scheduling index (enqueue_job's
        # ZADD has run server-side by the time the response is back). Capturing
        # it *before* the request — as this once did — put the cutoff on the
        # wrong side of an async boundary: the background dispatcher polls every
        # 0.5s independently, so a round firing in the [before-request,
        # urgent-in-index] gap would pop a sibling whose enqueue_time is past the
        # cutoff yet before urgent even existed to outrank it — a false AC-B1
        # miss (1/N flake). This cutoff excludes exactly that window; a genuine
        # urgent-tier miss (sibling dispatched after urgent is in the index) is
        # still caught. See the AC-B1 check in main().
        secs, micros = await arq_redis.time()
        ready_at = datetime.fromtimestamp(secs + micros / 1_000_000, tz=timezone.utc)
        return siblings, urgent_ids[0], ready_at

    heavy_ids, light_ids, (sibling_ids, urgent_id, ready_at), filler_id_lists = await asyncio.gather(
        heavy_fut, light_fut, _urgent_client_sequence(), asyncio.gather(*filler_futs)
    )

    filler_ids = [jid for batch in filler_id_lists for jid in batch]
    return Scenario(heavy_ids, light_ids, sibling_ids, urgent_id, ready_at, filler_ids)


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


async def _job_enqueue_time(arq_redis, job_id: str) -> datetime:
    """The instant dispatch_round() called arq's enqueue_job() for job_id —
    i.e. the real dispatcher's actual dispatch timestamp, millisecond
    resolution (arq stamps `enqueue_time` from `time.time()*1000`, see
    arq.connections.ArqRedis.enqueue_job). Read from the job's result envelope
    (`arq:result:<job_id>`, default keep_result=3600s — plenty for this run).

    The worker writes that key AFTER our own conn.set_job_status(..., "done")
    call returns (see worker.process_job) — a same-process, sub-millisecond
    race against wait_for_jobs() polling Postgres for "terminal" — hence the
    short retry instead of a single read.
    """
    job = Job(job_id, arq_redis)
    for _ in range(20):
        info = await job.result_info()
        if info is not None:
            return info.enqueue_time
        await asyncio.sleep(0.1)
    raise RuntimeError(f"no Arq result info for job {job_id} 2s after it went terminal in Postgres")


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
    p.add_argument("--authenticated", action="store_true",
                   help="Submit as real registered users with bearer tokens and no client_id "
                        "field, the way the web client does. Proves AC-B2 fairness across the "
                        "partitions real users land in, rather than across guest labels.")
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
    arq_redis = await arq_create_pool(RedisSettings.from_dsn(args.redis_url))
    return pg_pool, arq_redis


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

    pg_pool, arq_redis = await _connect(args)
    try:
        # Warm first, measure second — see wait_for_a_warm_worker's docstring.
        await wait_for_a_warm_worker(arq_redis, timeout_s=args.timeout_s)

        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as session:
            t_start = time.monotonic()
            scenario = await submit_scenario(session, args.host, args, arq_redis)
        logger.info("Submitted %d jobs across %d clients", total_docs, total_clients)

        # No dispatcher pump here — the shipped worker(s) dispatch for real
        # (see module docstring). We just wait for Postgres to show terminal.
        results, pending = await wait_for_jobs(pg_pool, scenario.all_job_ids, timeout_s=args.timeout_s)
        t_end = time.monotonic()

        # (b)'s data: read while arq_redis is still open (assertions run below,
        # after the `finally` closes it). Skipped if (d) is already going to
        # fail — see the `if not pending` guard.
        urgent_enqueue_time: datetime | None = None
        sibling_enqueue_times: dict[str, datetime] = {}
        if not pending:
            urgent_enqueue_time = await _job_enqueue_time(arq_redis, scenario.urgent_job_id)
            for jid in scenario.urgent_sibling_job_ids:
                sibling_enqueue_times[jid] = await _job_enqueue_time(arq_redis, jid)
    finally:
        await pg_pool.close()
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

        # (b) urgent-first (AC-B1): asserted on the real dispatcher's Arq
        # enqueue_time — the urgent job must have been enqueued to Arq before
        # ALL of its non-urgent siblings that were still preemptable (i.e.
        # dispatched after scenario.urgent_ready_at — see submit_scenario for
        # why a sibling dispatched before that instant isn't a fairness miss,
        # just a race the live dispatcher's background polling can legitimately
        # win before the urgent job exists). With a 1500ms mock delay +
        # semaphore pacing, dispatch rounds land seconds apart — far above
        # arq's 1ms enqueue_time resolution, so ties are not a practical
        # concern for whatever remains.
        preemptable = {j: t for j, t in sibling_enqueue_times.items() if t > scenario.urgent_ready_at}
        skipped = len(sibling_enqueue_times) - len(preemptable)
        if skipped:
            logger.info("(b) %d/%d siblings were already dispatched before the urgent job could exist "
                        "(race with the live dispatcher's background polling) — excluded from the check",
                        skipped, len(sibling_enqueue_times))
        # If EVERY sibling got excluded, this run proved nothing about AC-B1 —
        # that's a config/timing problem (e.g. --urgent-sibling-docs=0, or a
        # dispatch stall), not a pass.
        assert preemptable or not sibling_enqueue_times, (
            "(b) AC-B1 INCONCLUSIVE: all non-urgent siblings were already dispatched before the "
            "urgent job could exist — this run provides no evidence urgent jumps the queue"
        )
        earlier_siblings = [j for j, t in preemptable.items() if t <= urgent_enqueue_time]
        assert not earlier_siblings, (
            f"(b) AC-B1 FAILED: {len(earlier_siblings)}/{len(preemptable)} preemptable non-urgent "
            "siblings were enqueued to Arq before the urgent job that outranks them — the urgent "
            "tier is not jumping the queue"
        )
        if preemptable:
            note = f" ({skipped} pre-dispatched siblings excluded)" if skipped else ""
            print(f"(b) urgent job enqueued to Arq at {urgent_enqueue_time.isoformat()} — earliest of its "
                  f"{len(preemptable)} preemptable non-urgent siblings at "
                  f"{min(preemptable.values()).isoformat()}{note}")
        else:
            print(f"(b) urgent job enqueued to Arq at {urgent_enqueue_time.isoformat()} (no siblings configured)")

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
