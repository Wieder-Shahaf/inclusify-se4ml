"""Tests for CONTRACT-JOBS (T-B1.1): analysis_jobs creation, Redis index, batch upload."""
import uuid

import pytest
from unittest.mock import AsyncMock, MagicMock

from app.auth.users import current_user_optional
from app.core.config import settings
from app.main import app
from app.modules.queue.scheduling_index import (
    enqueue_job,
    client_queue_key,
    CLIENTS_KEY,
    URGENT_OFFSET,
)
from app.db import repository as repo


class _FakeRedis:
    def __init__(self):
        self.zsets: dict = {}
        self.sets: set = set()

    async def zadd(self, key, mapping):
        self.zsets.setdefault(key, {}).update(mapping)

    async def sadd(self, key, member):
        self.sets.add(member)


@pytest.mark.asyncio
async def test_enqueue_job_orders_urgent_ahead():
    r = _FakeRedis()
    await enqueue_job(r, "job-normal", "alice", 1000.0, urgent=False)
    await enqueue_job(r, "job-urgent", "alice", 1000.0, urgent=True)
    q = r.zsets[client_queue_key("alice")]
    assert q["job-normal"] == 1000.0
    assert q["job-urgent"] == 1000.0 - URGENT_OFFSET  # lower score → dispatched first
    assert "alice" in r.sets  # client registered for WFQ round-robin
    assert CLIENTS_KEY == "queue:clients"


@pytest.mark.asyncio
async def test_enqueue_job_noop_without_redis():
    # Redis optional — must not raise; PG remains the source of truth.
    await enqueue_job(None, "job-1", "bob", 1.0, urgent=True)


@pytest.mark.asyncio
async def test_create_job_inserts_and_returns_id():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"job_id": "job-123"})
    job_id = await repo.create_job(
        conn=conn, client_id="alice", document_id="doc-1", doc_length=42, urgent=True
    )
    assert job_id == "job-123"
    args = conn.fetchrow.await_args.args
    assert args[1:] == ("alice", "doc-1", 42, True)  # client_id, document_id, doc_length, urgent


@pytest.mark.asyncio
async def test_batch_upload_creates_n_jobs(test_client, monkeypatch):
    # Mock the heavy/external bits so this runs in CI (no Docling, Azurite, or DB).
    monkeypatch.setattr(
        "app.modules.ingestion.router.parse_document_async",
        AsyncMock(return_value={"text": "the sexual preference of the author", "page_count": 1, "detected_language": "en"}),
    )
    monkeypatch.setattr("app.modules.ingestion.router._blob_upload_file", AsyncMock(return_value="ref"))
    monkeypatch.setattr("app.modules.ingestion.router.enqueue_job", AsyncMock())
    monkeypatch.setattr("app.db.repository.create_document", AsyncMock(return_value="doc-x"))
    create_job = AsyncMock(side_effect=["job-1", "job-2"])
    monkeypatch.setattr("app.db.repository.create_job", create_job)

    files = [
        ("files", ("a.txt", b"hello one", "text/plain")),
        ("files", ("b.txt", b"hello two", "text/plain")),
    ]
    resp = await test_client.post(
        "/api/v1/ingestion/upload/batch",
        files=files,
        data={"client_id": "alice", "urgent": "true"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == 2
    assert len(body["jobs"]) == 2
    assert all(j["status"] == "queued" and j["urgent"] is True for j in body["jobs"])
    assert create_job.await_count == 2


@pytest.mark.asyncio
async def test_batch_upload_associates_documents_with_authenticated_user(test_client, monkeypatch):
    """T-B1.2: an authenticated caller's batch-uploaded documents are owned by
    them (so they surface in GET /api/v1/documents) — not left anonymous."""
    monkeypatch.setattr(
        "app.modules.ingestion.router.parse_document_async",
        AsyncMock(return_value={"text": "some text", "page_count": 1, "detected_language": "en"}),
    )
    monkeypatch.setattr("app.modules.ingestion.router._blob_upload_file", AsyncMock(return_value="ref"))
    monkeypatch.setattr("app.modules.ingestion.router.enqueue_job", AsyncMock())
    create_document = AsyncMock(return_value="doc-x")
    monkeypatch.setattr("app.db.repository.create_document", create_document)
    monkeypatch.setattr("app.db.repository.create_job", AsyncMock(return_value="job-1"))

    user = MagicMock()
    user.id = uuid.uuid4()
    app.dependency_overrides[current_user_optional] = lambda: user
    try:
        files = [("files", ("a.txt", b"hello", "text/plain"))]
        resp = await test_client.post(
            "/api/v1/ingestion/upload/batch",
            files=files,
            data={"client_id": "alice"},
        )
    finally:
        app.dependency_overrides.pop(current_user_optional, None)

    assert resp.status_code == 200, resp.text
    assert create_document.await_args.kwargs["user_id"] == user.id


@pytest.mark.asyncio
async def test_batch_upload_guest_stays_anonymous(test_client, monkeypatch):
    """No auth override — guests still get user_id=NULL (regression guard for
    the baseline anonymous flow, same fallback as /analyze)."""
    monkeypatch.setattr(
        "app.modules.ingestion.router.parse_document_async",
        AsyncMock(return_value={"text": "some text", "page_count": 1, "detected_language": "en"}),
    )
    monkeypatch.setattr("app.modules.ingestion.router._blob_upload_file", AsyncMock(return_value="ref"))
    monkeypatch.setattr("app.modules.ingestion.router.enqueue_job", AsyncMock())
    create_document = AsyncMock(return_value="doc-x")
    monkeypatch.setattr("app.db.repository.create_document", create_document)
    monkeypatch.setattr("app.db.repository.create_job", AsyncMock(return_value="job-1"))

    files = [("files", ("a.txt", b"hello", "text/plain"))]
    resp = await test_client.post(
        "/api/v1/ingestion/upload/batch",
        files=files,
        data={"client_id": "alice"},
    )

    assert resp.status_code == 200, resp.text
    assert create_document.await_args.kwargs["user_id"] is None


@pytest.mark.asyncio
async def test_batch_upload_404_when_queue_flag_off(test_client, monkeypatch):
    """NFR-X9: flag off must 404, indistinguishable from a baseline product
    that never shipped the queue route."""
    monkeypatch.setattr(settings, "FEATURE_QUEUE", False)

    files = [("files", ("a.txt", b"hello", "text/plain"))]
    resp = await test_client.post(
        "/api/v1/ingestion/upload/batch",
        files=files,
        data={"client_id": "alice"},
    )
    assert resp.status_code == 404
