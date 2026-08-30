"""Tests for the Arq worker job lifecycle (T-B2.1)."""
import asyncio

import pytest
from unittest.mock import AsyncMock

from app.modules.queue.worker import _shutdown, _startup, enqueue_for_processing, process_job


class _FakePool:
    """Minimal asyncpg-pool stand-in: acquire() yields a dummy conn."""
    def __init__(self, conn):
        self._conn = conn

    def acquire(self, *args, **kwargs):
        conn = self._conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False

        return _Ctx()


def _ctx():
    return {"db_pool": _FakePool(object())}


def _statuses(mock):
    # set_job_status(conn, job_id, status, ...) — status is positional arg 2
    return [c.args[2] for c in mock.await_args_list]


@pytest.mark.asyncio
async def test_process_job_queued_to_done(monkeypatch):
    monkeypatch.setattr("app.db.repository.get_job", AsyncMock(return_value={"status": "queued"}))
    set_status = AsyncMock()
    monkeypatch.setattr("app.db.repository.set_job_status", set_status)
    # T-B2.5: the analysis is exercised in test_tasks; here mock it to focus on lifecycle.
    analyze = AsyncMock(return_value="run-9")
    monkeypatch.setattr("app.modules.queue.worker.process_analysis", analyze)

    result = await process_job(_ctx(), "job-1")

    assert result == "done"
    assert _statuses(set_status) == ["running", "done"]
    analyze.assert_awaited_once()
    # the produced run is linked when marking done
    assert set_status.await_args_list[-1].kwargs.get("run_id") == "run-9"


@pytest.mark.asyncio
async def test_process_job_idempotent_when_terminal(monkeypatch):
    # Re-delivered after completion (worker restart) → no state change.
    monkeypatch.setattr("app.db.repository.get_job", AsyncMock(return_value={"status": "done"}))
    set_status = AsyncMock()
    monkeypatch.setattr("app.db.repository.set_job_status", set_status)

    result = await process_job(_ctx(), "job-1")

    assert result == "done"
    set_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_missing(monkeypatch):
    monkeypatch.setattr("app.db.repository.get_job", AsyncMock(return_value=None))
    set_status = AsyncMock()
    monkeypatch.setattr("app.db.repository.set_job_status", set_status)

    assert await process_job(_ctx(), "nope") == "missing"
    set_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_marks_failed_and_reraises(monkeypatch):
    monkeypatch.setattr("app.db.repository.get_job", AsyncMock(return_value={"status": "queued"}))
    set_status = AsyncMock()
    monkeypatch.setattr("app.db.repository.set_job_status", set_status)
    # the analysis blows up → job marked failed and the error re-raised
    monkeypatch.setattr(
        "app.modules.queue.worker.process_analysis",
        AsyncMock(side_effect=RuntimeError("boom")),
    )

    with pytest.raises(RuntimeError):
        await process_job(_ctx(), "job-1")

    assert _statuses(set_status) == ["running", "failed"]


@pytest.mark.asyncio
async def test_enqueue_for_processing_uses_deterministic_job_id():
    # BUG 2 regression: a random Arq id let the in-flight re-dispatch race
    # (reprioritize_client re-ZADDs a job still PG status='queued') deliver
    # the same job to Arq twice. _job_id=job_id makes the resubmit a no-op.
    arq = AsyncMock()

    await enqueue_for_processing(arq, "job-123")

    arq.enqueue_job.assert_awaited_once_with("process_job", "job-123", otel={}, _job_id="job-123")


@pytest.mark.asyncio
async def test_dispatcher_task_starts_on_startup_and_stops_on_shutdown(monkeypatch):
    # BUG 1 regression: run_dispatcher() had no caller anywhere. It must now
    # start with the worker process and stop cleanly on shutdown.
    monkeypatch.setattr("app.modules.queue.worker.create_db_pool", AsyncMock(return_value=AsyncMock()))

    started = asyncio.Event()

    async def _fake_run_dispatcher(redis_client, pool, arq_redis):
        started.set()
        await asyncio.sleep(3600)  # would hang forever if _shutdown didn't cancel it

    monkeypatch.setattr("app.modules.queue.dispatcher.run_dispatcher", _fake_run_dispatcher)

    ctx = {"redis": AsyncMock()}
    await _startup(ctx)
    await asyncio.wait_for(started.wait(), timeout=1)
    task = ctx["dispatcher_task"]
    assert not task.done()

    await _shutdown(ctx)

    assert task.cancelled()


# ── Cancelled-job 24h reclaim (purge) ────────────────────────────────────────

class _PurgeConn:
    """Stand-in conn: fetch() returns the deleted rows; fetchval() answers the
    'is this ref still referenced?' orphan check (default: nothing survives)."""
    def __init__(self, deleted_rows, still_used_refs=()):
        self.deleted_rows = deleted_rows
        self.still_used = set(still_used_refs)
        self.fetch_sql = None
        self.fetch_args = None

    async def fetch(self, sql, *args):
        self.fetch_sql = sql
        self.fetch_args = args
        return self.deleted_rows

    async def fetchval(self, sql, *args):
        return 1 if args[0] in self.still_used else None


@pytest.mark.asyncio
async def test_purge_cancelled_returns_count_refs_and_guards():
    from app.db import repository as repo

    rows = [
        {"text_storage_ref": "texts/abc", "file_storage_ref": None},
        {"text_storage_ref": "texts/def", "file_storage_ref": "files/x"},
    ]
    conn = _PurgeConn(rows)
    count, orphans = await repo.purge_cancelled(conn)

    assert count == 2
    assert set(orphans) == {"texts/abc", "texts/def", "files/x"}
    assert conn.fetch_args == (24,)                    # default 24h window, parameterized
    assert "cancelled" in conn.fetch_sql
    assert "succeeded" in conn.fetch_sql               # never nukes a good analysis
    assert "make_interval" in conn.fetch_sql


@pytest.mark.asyncio
async def test_purge_cancelled_keeps_blobs_still_referenced():
    """Content-addressed blobs: a ref shared by a surviving doc is NOT orphaned."""
    from app.db import repository as repo

    rows = [{"text_storage_ref": "texts/shared", "file_storage_ref": None}]
    conn = _PurgeConn(rows, still_used_refs={"texts/shared"})
    count, orphans = await repo.purge_cancelled(conn)

    assert count == 1
    assert orphans == []                               # blob kept — another doc uses it


@pytest.mark.asyncio
async def test_purge_cancelled_handles_empty_result():
    from app.db import repository as repo

    assert await repo.purge_cancelled(_PurgeConn([])) == (0, [])


@pytest.mark.asyncio
async def test_cron_purge_deletes_orphaned_blobs(monkeypatch):
    from app.modules.queue import worker

    monkeypatch.setattr("app.db.repository.purge_cancelled",
                        AsyncMock(return_value=(2, ["texts/a", "files/b"])))
    blob_delete = AsyncMock(return_value=True)
    monkeypatch.setattr(worker.blob_storage, "delete", blob_delete)

    deleted = await worker.purge_cancelled_jobs(_ctx())

    assert deleted == 2
    assert blob_delete.await_count == 2                # both orphaned blobs removed


@pytest.mark.asyncio
async def test_process_job_cancelled_during_run_discards_result(monkeypatch):
    """A cancel that lands while the job is running must win: the produced run is
    discarded and the job stays 'cancelled', not resurrected to 'done'."""
    # get_job: 'queued' at pickup, then 'cancelled' on the post-run re-check.
    monkeypatch.setattr("app.db.repository.get_job",
                        AsyncMock(side_effect=[{"status": "queued"}, {"status": "cancelled"}]))
    set_status = AsyncMock()
    monkeypatch.setattr("app.db.repository.set_job_status", set_status)
    delete_run = AsyncMock()
    monkeypatch.setattr("app.db.repository.delete_run", delete_run)
    monkeypatch.setattr("app.modules.queue.worker.process_analysis", AsyncMock(return_value="run-9"))

    result = await process_job(_ctx(), "job-1")

    assert result == "cancelled"
    delete_run.assert_awaited_once()
    assert "run-9" in delete_run.await_args.args
    assert "done" not in _statuses(set_status)          # never resurrected


@pytest.mark.asyncio
async def test_delete_document_returns_orphan_refs():
    from app.db import repository as repo

    conn = _PurgeConn([{"text_storage_ref": "texts/x", "file_storage_ref": "files/y"}])
    orphans = await repo.delete_document(conn, "doc-1")
    assert set(orphans) == {"texts/x", "files/y"}


@pytest.mark.asyncio
async def test_delete_document_keeps_shared_blob():
    from app.db import repository as repo

    conn = _PurgeConn([{"text_storage_ref": "texts/shared", "file_storage_ref": None}],
                      still_used_refs={"texts/shared"})
    assert await repo.delete_document(conn, "doc-1") == []


def test_worker_job_timeout_covers_real_pdf_jobs():
    """arq's 300s default killed a 12-page PDF job mid-suggestion (Docling +
    analysis gather + suggestion tail legitimately exceed it)."""
    from app.modules.queue.worker import WorkerSettings

    assert WorkerSettings.job_timeout == 900


class _FakeRedisTime:
    """Redis stand-in with a controllable server clock and a real-enough zset."""

    def __init__(self, now: float = 1_000_000.0):
        self.now = now
        self.z: dict[str, float] = {}    # seen
        self.z2: dict[str, float] = {}   # warm

    def _set(self, key):
        from app.modules.queue.presence import WORKER_WARM_ZSET
        return self.z2 if key == WORKER_WARM_ZSET else self.z

    async def time(self):
        return int(self.now), int((self.now % 1) * 1_000_000)

    async def zadd(self, key, mapping):
        self._set(key).update(mapping)

    async def zrem(self, key, member):
        self._set(key).pop(member, None)

    async def zremrangebyscore(self, key, lo, hi):
        cutoff = float(str(hi).lstrip("("))
        d = self._set(key)
        for m in [m for m, sc in d.items() if sc <= cutoff]:
            del d[m]

    async def zcount(self, key, lo, hi):
        cutoff = float(str(lo).lstrip("("))
        return sum(1 for sc in self._set(key).values() if sc > cutoff)


@pytest.mark.asyncio
async def test_warm_worker_set_decays_instead_of_latching():
    """A worker that stops beating must stop counting as warm.

    This is why presence is a scored set and not a flag: a flag survives the
    worker that set it, so a replica that warmed and then died would report a
    warm queue to anything that asked — including the stress harness, whose
    timing bounds are only meaningful against a running system.
    """
    from app.modules.queue.presence import (
        WORKER_WARM_HEARTBEAT_S,
        WORKER_WARM_STALE_AFTER_S,
        count_workers,
        publish_presence,
    )

    r = _FakeRedisTime()
    await publish_presence(r, warm=True)
    assert await count_workers(r) == (1, 1)

    r.now += WORKER_WARM_HEARTBEAT_S
    await publish_presence(r, warm=True)
    assert await count_workers(r) == (1, 1), "a beating worker must stay warm"

    r.now += WORKER_WARM_STALE_AFTER_S + 1
    assert await count_workers(r) == (0, 0), "a silent worker must not still read as warm"
    assert r.z == {} and r.z2 == {}, "decayed entries should be pruned, not just filtered"


@pytest.mark.asyncio
async def test_a_partly_warm_fleet_does_not_read_as_ready(monkeypatch):
    """One warm replica among cold ones must not satisfy a readiness check.

    `--scale worker=N` starts N replicas that each warm independently. Gating on
    "at least one warm" would open the measured window while the rest were still
    loading models, and their jobs would pay that cost — which is what inflated
    the queue-stress bounds in the first place. `seen` is the denominator that
    makes the difference visible.
    """
    from app.modules.queue.presence import count_workers, publish_presence

    from app.modules.queue import presence as presence_mod

    r = _FakeRedisTime()
    # Two replicas start; only the first finishes warming. A second replica is a
    # second process, so it differs by its id — patch that rather than teaching
    # the fake to rewrite members, which would disagree with zrem.
    await publish_presence(r, warm=True)
    monkeypatch.setattr(presence_mod, "worker_id", lambda: "replica-2:2")
    await publish_presence(r, warm=False)

    seen, warm = await count_workers(r)
    assert (seen, warm) == (2, 1), f"expected a 1-of-2 fleet, got warm={warm} seen={seen}"
    assert warm != seen, "a partly warm fleet must not satisfy warm == seen"

    # It finishes warming — now the fleet is ready.
    await publish_presence(r, warm=True)
    assert await count_workers(r) == (2, 2)


@pytest.mark.asyncio
async def test_shutdown_leaves_the_warm_set_immediately():
    """A clean shutdown deregisters rather than waiting to decay out."""
    from app.modules.queue.presence import count_workers, publish_presence

    r = _FakeRedisTime()
    await publish_presence(r, warm=True)
    assert await count_workers(r) == (1, 1)

    await _shutdown({"redis": r, "presence_task": None, "dispatcher_task": None})
    assert await count_workers(r) == (0, 0), "shutdown should have removed this replica"


@pytest.mark.asyncio
async def test_a_restarted_replica_does_not_inherit_its_own_warmth():
    """A replica that crashes and restarts must come back cold.

    Containerised workers restart as PID 1 on the same hostname, so a restart
    reuses the same id, and a crash runs no shutdown to deregister. Without an
    explicit retraction the previous life's warm entry is still inside the
    freshness window, and the fleet reads fully warm while this replica is
    loading models — the gate would open on exactly the state it exists to
    reject.
    """
    from app.modules.queue.presence import count_workers, publish_presence

    r = _FakeRedisTime()
    await publish_presence(r, warm=True)
    assert await count_workers(r) == (1, 1)

    # Crash: no shutdown runs. Restart: same id, and not yet warm.
    await publish_presence(r, warm=False)
    seen, warm = await count_workers(r)
    assert (seen, warm) == (1, 0), (
        f"a restarted replica inherited its own warmth: seen={seen} warm={warm}"
    )

    # And it becomes warm again only once it actually finishes warming.
    await publish_presence(r, warm=True)
    assert await count_workers(r) == (1, 1)


def test_presence_stays_importable_without_the_backend_dependencies():
    """presence.py must not grow an import the queue-stress harness cannot meet.

    That harness runs on a bare CI runner with four packages installed, not in
    the backend image. Reaching app.core.blob_storage — and therefore the Azure
    SDK — from this import path kills it before it runs a single assertion,
    which is exactly how this module came to be separate from worker.py.
    """
    import ast
    import pathlib

    from app.modules.queue import presence

    tree = ast.parse(pathlib.Path(presence.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    assert imported <= {"os", "socket"}, (
        f"presence.py grew imports beyond the stdlib: {sorted(imported - {'os', 'socket'})} — "
        f"the queue-stress harness imports this module on a runner that has none of them"
    )
