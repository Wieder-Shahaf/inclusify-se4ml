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
async def test_process_analysis_raises_without_text(monkeypatch):
    monkeypatch.setattr(
        "app.db.repository.get_document",
        AsyncMock(return_value={"document_id": "doc-1", "text_storage_ref": None, "language": "en"}),
    )
    monkeypatch.setattr("app.modules.queue.tasks.download_text", AsyncMock(return_value=None))
    with pytest.raises(RuntimeError):
        await process_analysis(_FakeConn(), {"job_id": "j", "document_id": "doc-1", "client_id": "a"})
