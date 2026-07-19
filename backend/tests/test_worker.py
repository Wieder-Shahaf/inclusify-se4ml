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
