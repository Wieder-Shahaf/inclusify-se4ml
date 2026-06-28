"""Tests for the Arq worker job lifecycle (T-B2.1)."""
import pytest
from unittest.mock import AsyncMock

from app.modules.queue.worker import process_job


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

    result = await process_job(_ctx(), "job-1")

    assert result == "done"
    assert _statuses(set_status) == ["running", "done"]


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
    # running → ok, done → raises, failed → ok
    set_status = AsyncMock(side_effect=[None, RuntimeError("boom"), None])
    monkeypatch.setattr("app.db.repository.set_job_status", set_status)

    with pytest.raises(RuntimeError):
        await process_job(_ctx(), "job-1")

    assert _statuses(set_status) == ["running", "done", "failed"]
