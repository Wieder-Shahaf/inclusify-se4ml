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

class _CapturingConn:
    """Records the last execute() SQL+args and returns a fixed status tag."""
    def __init__(self, tag="DELETE 3"):
        self.tag = tag
        self.sql = None
        self.args = None

    async def execute(self, sql, *args):
        self.sql = sql
        self.args = args
        return self.tag


@pytest.mark.asyncio
async def test_purge_cancelled_parses_count_and_guards():
    from app.db import repository as repo

    conn = _CapturingConn("DELETE 5")
    n = await repo.purge_cancelled(conn)

    assert n == 5
    assert conn.args == (24,)                          # default 24h window, parameterized
    assert "cancelled" in conn.sql
    assert "succeeded" in conn.sql                     # never nukes a good analysis
    assert "make_interval" in conn.sql


@pytest.mark.asyncio
async def test_purge_cancelled_handles_empty_result():
    from app.db import repository as repo

    assert await repo.purge_cancelled(_CapturingConn("DELETE 0")) == 0
    assert await repo.purge_cancelled(_CapturingConn("")) == 0     # defensive parse


@pytest.mark.asyncio
async def test_cron_purge_uses_pool(monkeypatch):
    from app.modules.queue.worker import purge_cancelled_jobs

    purge = AsyncMock(return_value=2)
    monkeypatch.setattr("app.db.repository.purge_cancelled", purge)

    deleted = await purge_cancelled_jobs(_ctx())

    assert deleted == 2
    purge.assert_awaited_once()
