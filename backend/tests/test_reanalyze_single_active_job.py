"""One document can have only one queued/running job.

Regression for the audit finding: four concurrent
POST /api/v1/documents/{id}/reanalyze calls -- a double-clicked button -- each
returned 200 and each created a job, so one user action bought four model
workloads and left the document with five runs.

Two guards, tested separately because they cover different cases:
  * the handler's pre-check, for clicks that arrive one after another;
  * the partial unique index (migration 014), for clicks that arrive together,
    which the pre-check alone cannot catch.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest

from app.core.config import settings

USER_ID = uuid.uuid4()
DOC_ID = uuid.uuid4()


def _make_user():
    u = MagicMock()
    u.id = USER_ID
    return u


@pytest.fixture
def reanalyze_client(test_client, mock_pool, monkeypatch):
    from app.auth.users import current_active_user
    from app.main import app

    monkeypatch.setattr(settings, "FEATURE_QUEUE", True)
    app.dependency_overrides[current_active_user] = _make_user

    monkeypatch.setattr(
        "app.modules.documents.router.repo.get_document",
        AsyncMock(return_value={
            "user_id": USER_ID, "deleted_at": None,
            "text_storage_ref": "blob://text", "file_storage_ref": None,
        }),
    )
    monkeypatch.setattr(
        "app.modules.documents.router.blob_storage.download_text",
        AsyncMock(return_value="some stored text"),
    )
    monkeypatch.setattr(
        "app.modules.documents.router.enqueue_job", AsyncMock(return_value=None)
    )
    yield test_client
    app.dependency_overrides.pop(current_active_user, None)


@pytest.mark.asyncio
async def test_reanalyze_while_a_job_is_active_returns_409(reanalyze_client, monkeypatch):
    """The sequential double-click case, caught by the handler's pre-check."""
    monkeypatch.setattr(
        "app.modules.documents.router.repo.get_active_job_for_document",
        AsyncMock(return_value={"job_id": uuid.uuid4(), "client_id": str(USER_ID)}),
    )
    created = AsyncMock()
    monkeypatch.setattr("app.modules.documents.router.repo.create_job", created)

    resp = await reanalyze_client.post(f"/api/v1/documents/{DOC_ID}/reanalyze")

    assert resp.status_code == 409
    created.assert_not_awaited()


@pytest.mark.asyncio
async def test_index_violation_becomes_409_not_500(reanalyze_client, monkeypatch):
    """The simultaneous case: the pre-check passes, the index rejects the insert."""
    monkeypatch.setattr(
        "app.modules.documents.router.repo.get_active_job_for_document",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "app.modules.documents.router.repo.create_job",
        AsyncMock(side_effect=asyncpg.UniqueViolationError("uq_active_job_per_document")),
    )

    resp = await reanalyze_client.post(f"/api/v1/documents/{DOC_ID}/reanalyze")

    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_reanalyze_with_no_active_job_still_queues(reanalyze_client, monkeypatch):
    """The guard must not break the ordinary re-analyze path."""
    monkeypatch.setattr(
        "app.modules.documents.router.repo.get_active_job_for_document",
        AsyncMock(return_value=None),
    )
    job_id = uuid.uuid4()
    monkeypatch.setattr(
        "app.modules.documents.router.repo.create_job", AsyncMock(return_value=job_id)
    )

    resp = await reanalyze_client.post(f"/api/v1/documents/{DOC_ID}/reanalyze")

    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"
