"""Tests for queue telemetry metrics (T-F2.1, CONTRACT-OTEL, AC-F3).

Uses a locally-constructed MeterProvider + InMemoryMetricReader per test (never
installed globally — same isolation approach as test_telemetry.py) and rebinds
queue_metrics' module-level instruments onto it via monkeypatch, so recorded
data points can be read back and asserted without touching the OTel SDK's
process-global provider from the shared test process.
"""
import asyncio
from datetime import datetime, timedelta

import pytest
from unittest.mock import AsyncMock

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from app.core.config import settings
from app.core.telemetry import queue_metrics
from app.modules.queue import semaphore
from app.modules.queue.semaphore import model_call_slot
from app.modules.queue.tasks import process_analysis


def _metric(reader, name):
    data = reader.get_metrics_data()
    for rm in data.resource_metrics:
        for sm in rm.scope_metrics:
            for metric in sm.metrics:
                if metric.name == name:
                    return metric
    return None


def _points(reader, name):
    metric = _metric(reader, name)
    return list(metric.data.data_points) if metric else []


@pytest.fixture
def local_metrics(monkeypatch):
    """Rebind every queue_metrics instrument to a fresh local meter."""
    reader = InMemoryMetricReader()
    meter = MeterProvider(metric_readers=[reader]).get_meter("test")

    monkeypatch.setattr(queue_metrics, "job_wait_seconds", meter.create_histogram("inclusify_job_wait_seconds", unit="s"))
    monkeypatch.setattr(queue_metrics, "job_processing_seconds", meter.create_histogram("inclusify_job_processing_seconds", unit="s"))
    monkeypatch.setattr(queue_metrics, "jobs_completed_total", meter.create_counter("inclusify_jobs_completed_total"))
    monkeypatch.setattr(queue_metrics, "queue_depth", meter.create_up_down_counter("inclusify_queue_depth"))
    monkeypatch.setattr(queue_metrics, "semaphore_in_use", meter.create_up_down_counter("inclusify_semaphore_in_use"))
    monkeypatch.setattr(
        queue_metrics, "semaphore_capacity",
        meter.create_observable_gauge("inclusify_semaphore_capacity", callbacks=[queue_metrics._capacity_callback]),
    )
    return reader


class _FakeConn:
    """Only needs transaction() — repo calls are mocked (mirrors test_tasks.py)."""
    def transaction(self):
        class _Tx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *exc):
                return False

        return _Tx()


# --- direct emit-helper assertions ---

def test_record_enqueue_and_dispatch_track_depth(local_metrics):
    queue_metrics.record_enqueue()
    queue_metrics.record_enqueue()
    queue_metrics.record_dispatch()

    points = _points(local_metrics, "inclusify_queue_depth")
    assert points[0].value == 1  # net: +1 +1 -1


def test_record_job_start_records_wait_with_attrs(local_metrics):
    queue_metrics.record_job_start("alice", True, 4.2)

    points = _points(local_metrics, "inclusify_job_wait_seconds")
    assert points[0].sum == pytest.approx(4.2)
    assert points[0].attributes == {"client": "alice", "urgent": True}


def test_record_job_end_records_processing_and_completed_counter(local_metrics):
    queue_metrics.record_job_end("bob", "done", 1.5)

    proc = _points(local_metrics, "inclusify_job_processing_seconds")[0]
    assert proc.sum == pytest.approx(1.5)
    assert proc.attributes == {"client": "bob"}

    completed = _points(local_metrics, "inclusify_jobs_completed_total")[0]
    assert completed.value == 1
    assert completed.attributes == {"client": "bob", "status": "done"}


def test_record_job_end_failed_status_attr(local_metrics):
    queue_metrics.record_job_end("bob", "failed", 0.1)

    completed = _points(local_metrics, "inclusify_jobs_completed_total")[0]
    assert completed.attributes == {"client": "bob", "status": "failed"}


def test_semaphore_capacity_gauge_reads_settings(local_metrics, monkeypatch):
    monkeypatch.setattr(settings, "QUEUE_MAX_CONCURRENT", 7)
    points = _points(local_metrics, "inclusify_semaphore_capacity")
    assert points[0].value == 7


def test_wait_and_processing_never_go_negative(local_metrics):
    # Clock skew / a job that "started" before its own submit timestamp must
    # clamp to 0, never emit a negative duration.
    queue_metrics.record_job_start("alice", False, -3.0)
    queue_metrics.record_job_end("alice", "done", -1.0)

    assert _points(local_metrics, "inclusify_job_wait_seconds")[0].sum == 0.0
    assert _points(local_metrics, "inclusify_job_processing_seconds")[0].sum == 0.0


def test_emit_helpers_are_exception_safe(local_metrics, monkeypatch):
    """A broken instrument must never propagate out of a record_*() call —
    metrics must never fail a job."""
    def _boom(*a, **k):
        raise RuntimeError("exporter blew up")

    monkeypatch.setattr(queue_metrics.job_wait_seconds, "record", _boom)
    queue_metrics.record_job_start("alice", False, 1.0)  # must not raise


# --- semaphore wrapper: in_use tracks concurrent slots and returns to 0 ---

@pytest.mark.asyncio
async def test_semaphore_in_use_returns_to_zero_after_concurrent_slots(local_metrics, monkeypatch):
    monkeypatch.setattr(settings, "QUEUE_MAX_CONCURRENT", 3)
    semaphore._semaphore = None
    try:
        peak = {"cur": 0, "max": 0}

        async def worker():
            async with model_call_slot():
                peak["cur"] += 1
                peak["max"] = max(peak["max"], peak["cur"])
                await asyncio.sleep(0.01)
                peak["cur"] -= 1

        await asyncio.gather(*[worker() for _ in range(9)])
    finally:
        semaphore._semaphore = None

    assert peak["max"] <= 3
    points = _points(local_metrics, "inclusify_semaphore_in_use")
    assert points[0].value == 0  # every acquire released — no leaked slots


# --- through process_analysis (worker job body, T-B2.5) ---

@pytest.mark.asyncio
async def test_process_analysis_success_emits_wait_processing_completed(local_metrics, monkeypatch):
    settings.LLM_PROVIDER = "mock"
    settings.MOCK_LLM_DELAY_MS = 0
    try:
        monkeypatch.setattr(
            "app.modules.queue.tasks.download_text",
            AsyncMock(return_value="the sexual preference of the author"),
        )
        monkeypatch.setattr(
            "app.db.repository.get_document",
            AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": "blob://x/y.txt", "language": "en"}),
        )
        monkeypatch.setattr("app.db.repository.create_run", AsyncMock(return_value="run-1"))
        monkeypatch.setattr("app.db.repository.insert_finding", AsyncMock(return_value="f-1"))
        monkeypatch.setattr("app.db.repository.insert_suggestion", AsyncMock())
        monkeypatch.setattr("app.db.repository.finish_run", AsyncMock())
        monkeypatch.setattr("app.modules.queue.tasks.publish_to_user", AsyncMock())

        job = {
            "job_id": "j-1", "document_id": "doc-1", "client_id": "alice",
            "urgent": True, "submitted_at": datetime.utcnow() - timedelta(seconds=5),
        }
        run_id = await process_analysis(_FakeConn(), job, redis_client=object())

        assert run_id == "run-1"

        wait = _points(local_metrics, "inclusify_job_wait_seconds")[0]
        assert wait.sum >= 4.5  # ~5s wait, allow scheduling jitter
        assert wait.attributes == {"client": "alice", "urgent": True}

        proc = _points(local_metrics, "inclusify_job_processing_seconds")[0]
        assert proc.attributes == {"client": "alice"}

        completed = _points(local_metrics, "inclusify_jobs_completed_total")[0]
        assert completed.attributes == {"client": "alice", "status": "done"}
    finally:
        settings.LLM_PROVIDER = "vllm"


@pytest.mark.asyncio
async def test_process_analysis_failure_emits_failed_status(local_metrics, monkeypatch):
    monkeypatch.setattr(
        "app.db.repository.get_document",
        AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": None, "file_storage_ref": None, "language": "en"}),
    )
    monkeypatch.setattr("app.modules.queue.tasks.download_text", AsyncMock(return_value=None))

    job = {
        "job_id": "j-1", "document_id": "doc-1", "client_id": "alice",
        "urgent": False, "submitted_at": datetime.utcnow(),
    }
    with pytest.raises(RuntimeError):
        await process_analysis(_FakeConn(), job)

    completed = _points(local_metrics, "inclusify_jobs_completed_total")[0]
    assert completed.attributes == {"client": "alice", "status": "failed"}


@pytest.mark.asyncio
async def test_process_analysis_without_submitted_at_skips_wait_sample(local_metrics, monkeypatch):
    """Older/hand-built job dicts (no submitted_at, per test_tasks.py) must
    still process cleanly — the wait sample is just skipped, not an error."""
    monkeypatch.setattr(
        "app.db.repository.get_document",
        AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": None, "file_storage_ref": None, "language": "en"}),
    )
    monkeypatch.setattr("app.modules.queue.tasks.download_text", AsyncMock(return_value=None))

    with pytest.raises(RuntimeError):
        await process_analysis(_FakeConn(), {"job_id": "j", "document_id": "doc-1", "client_id": "a"})

    assert _metric(local_metrics, "inclusify_job_wait_seconds") is None
    completed = _points(local_metrics, "inclusify_jobs_completed_total")[0]
    assert completed.attributes == {"client": "a", "status": "failed"}


# --- queue_depth decrement lives at the queued→running transition (worker) ---

@pytest.mark.asyncio
async def test_queue_depth_decrements_once_on_pickup_not_on_redelivery(local_metrics, monkeypatch):
    """queue_depth −1 fires exactly once, when a job goes queued→running. A
    crash-redelivery (status already 'running') must NOT decrement again — the
    dispatcher re-pops a still-'queued' job every round, so a pop-side hook
    would drift the gauge negative under load (AC-F3)."""
    from app.modules.queue import worker

    monkeypatch.setattr("app.db.repository.set_job_status", AsyncMock())
    monkeypatch.setattr("app.modules.queue.worker.process_analysis", AsyncMock(return_value="run-1"))

    class _Pool:
        def acquire(self):
            class _Ctx:
                async def __aenter__(self):
                    return object()

                async def __aexit__(self, *exc):
                    return False

            return _Ctx()

    ctx = {"db_pool": _Pool()}

    # first pickup: queued → running → one decrement
    monkeypatch.setattr("app.db.repository.get_job", AsyncMock(return_value={"status": "queued"}))
    await worker.process_job(ctx, "j1")
    # crash-redelivery: status already 'running' → no further decrement
    monkeypatch.setattr("app.db.repository.get_job", AsyncMock(return_value={"status": "running"}))
    await worker.process_job(ctx, "j1")

    assert _points(local_metrics, "inclusify_queue_depth")[0].value == -1
