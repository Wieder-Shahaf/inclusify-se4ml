"""Tests for the worker job body (T-B2.5): analyze → persist → notify."""
import pytest
from unittest.mock import AsyncMock

from app.core.config import settings
from app.modules.queue.tasks import process_analysis


class _FakeConn:
    """Only needs transaction() — repo calls are mocked."""
    def transaction(self):
        class _Tx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *exc):
                return False

        return _Tx()


@pytest.mark.asyncio
async def test_process_analysis_mockllm(monkeypatch):
    settings.LLM_PROVIDER = "mock"      # real, deterministic provider (DoD)
    settings.MOCK_LLM_DELAY_MS = 0
    try:
        monkeypatch.setattr(
            "app.modules.queue.tasks.download_text",
            AsyncMock(return_value="the sexual preference of the author and the sex change"),
        )
        monkeypatch.setattr(
            "app.db.repository.get_document",
            AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": "blob://x/y.txt", "language": "en"}),
        )
        monkeypatch.setattr("app.db.repository.create_run", AsyncMock(return_value="run-1"))
        insert_finding = AsyncMock(return_value="f-1")
        monkeypatch.setattr("app.db.repository.insert_finding", insert_finding)
        monkeypatch.setattr("app.db.repository.insert_suggestion", AsyncMock())
        monkeypatch.setattr("app.db.repository.finish_run", AsyncMock())
        publish = AsyncMock()
        monkeypatch.setattr("app.modules.queue.tasks.publish_to_user", publish)

        job = {"job_id": "j-1", "document_id": "doc-1", "client_id": "alice"}
        run_id = await process_analysis(_FakeConn(), job, redis_client=object())

        assert run_id == "run-1"
        assert insert_finding.await_count >= 2          # mock flags "sexual preference" + "sex change"
        # exactly one report_ready, to the owner, with the document id
        assert publish.await_count == 1
        _redis, target, env = publish.await_args.args
        assert target == "alice"
        assert env == {"event": "report_ready", "document_id": "doc-1", "report_id": None}
    finally:
        settings.LLM_PROVIDER = "vllm"


@pytest.mark.asyncio
async def test_process_analysis_extracts_from_file_when_no_text(monkeypatch):
    """Fast-intake doc: no stored text, worker extracts from the raw file, then
    persists the extracted text (set_document_text) and analyzes it."""
    settings.LLM_PROVIDER = "mock"
    settings.MOCK_LLM_DELAY_MS = 0
    try:
        monkeypatch.setattr(
            "app.db.repository.get_document",
            AsyncMock(return_value={
                "document_id": "doc-2", "text_storage_ref": None,
                "file_storage_ref": "files/abc.txt", "original_filename": "abc.txt",
                "language": "auto",
            }),
        )
        monkeypatch.setattr("app.modules.queue.tasks.blob_storage.get", AsyncMock(return_value=b"raw bytes"))
        monkeypatch.setattr("app.modules.queue.tasks.blob_storage.upload_text", AsyncMock(return_value="texts/abc.txt"))
        parse = AsyncMock(return_value={"text": "the sexual preference of the author", "detected_language": "en", "page_count": 1})
        monkeypatch.setattr("app.modules.ingestion.service.parse_document_async", parse)
        set_text = AsyncMock()
        monkeypatch.setattr("app.db.repository.set_document_text", set_text)
        monkeypatch.setattr("app.db.repository.create_run", AsyncMock(return_value="run-2"))
        monkeypatch.setattr("app.db.repository.insert_finding", AsyncMock(return_value="f-2"))
        monkeypatch.setattr("app.db.repository.insert_suggestion", AsyncMock())
        monkeypatch.setattr("app.db.repository.finish_run", AsyncMock())
        monkeypatch.setattr("app.modules.queue.tasks.publish_to_user", AsyncMock())

        run_id = await process_analysis(_FakeConn(), {"job_id": "j-2", "document_id": "doc-2", "client_id": "bob"}, redis_client=object())

        assert run_id == "run-2"
        parse.assert_awaited_once()          # extracted from the raw file
        set_text.assert_awaited_once()       # extracted text persisted for reuse
    finally:
        settings.LLM_PROVIDER = "vllm"


@pytest.mark.asyncio
async def test_process_analysis_raises_without_text(monkeypatch):
    monkeypatch.setattr(
        "app.db.repository.get_document",
        AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": None, "file_storage_ref": None, "language": "en"}),
    )
    monkeypatch.setattr("app.modules.queue.tasks.download_text", AsyncMock(return_value=None))
    with pytest.raises(RuntimeError):
        await process_analysis(_FakeConn(), {"job_id": "j", "document_id": "doc-1", "client_id": "a"})


@pytest.mark.asyncio
async def test_process_analysis_fails_when_model_unavailable(monkeypatch):
    """A dead vLLM (all calls fail) must fail the job — never persist a
    'succeeded, 0 findings, score 100' run the user would read as clean."""
    from app.modules.analysis.call_metrics import CallMetrics

    class _DeadProvider:
        async def analyze(self, text, language="auto", chunks=None):
            metrics = CallMetrics(total_sentences=3)
            metrics.llm_calls = 3
            metrics.llm_successes = 0
            return [], "llm", metrics

    monkeypatch.setattr("app.modules.queue.tasks.get_provider", lambda: _DeadProvider())
    monkeypatch.setattr(
        "app.db.repository.get_document",
        AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": "blob://x/y.txt", "language": "en"}),
    )
    monkeypatch.setattr("app.modules.queue.tasks.download_text", AsyncMock(return_value="some document text"))
    create_run = AsyncMock(return_value="run-x")
    monkeypatch.setattr("app.db.repository.create_run", create_run)

    with pytest.raises(RuntimeError, match="model unavailable"):
        await process_analysis(_FakeConn(), {"job_id": "j", "document_id": "doc-1", "client_id": "a"})
    create_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_analysis_fails_on_detector_unavailable_flag(monkeypatch):
    """The gather-timeout path records ZERO calls (nothing to count, breaker
    closed) — the detector's explicit llm_unavailable flag must still fail the
    job instead of persisting an empty 'clean' run."""
    from app.modules.analysis.call_metrics import CallMetrics

    class _TimedOutProvider:
        async def analyze(self, text, language="auto", chunks=None):
            metrics = CallMetrics(total_sentences=2)  # no calls recorded at all
            metrics.llm_unavailable = True
            return [], "llm", metrics

    monkeypatch.setattr("app.modules.queue.tasks.get_provider", lambda: _TimedOutProvider())
    monkeypatch.setattr(
        "app.db.repository.get_document",
        AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": "blob://x/y.txt", "language": "en"}),
    )
    monkeypatch.setattr("app.modules.queue.tasks.download_text", AsyncMock(return_value="some document text"))
    create_run = AsyncMock(return_value="run-x")
    monkeypatch.setattr("app.db.repository.create_run", create_run)

    with pytest.raises(RuntimeError, match="model unavailable"):
        await process_analysis(_FakeConn(), {"job_id": "j", "document_id": "doc-1", "client_id": "a"})
    create_run.assert_not_awaited()
