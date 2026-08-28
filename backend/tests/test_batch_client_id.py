"""The queue partition key is derived from the caller, never from the request.

client_id is both the weighted-fair-queue partition key and the WebSocket
channel report_ready is published to. Regression for two audit findings that
shared this one cause:

  * the web client sends no client_id, so every authenticated upload defaulted
    to "anonymous" -- report_ready went to a channel nobody listens on
    (verified end to end: an upload reached status `done` with no event on the
    uploader's own socket) and every signed-in user shared one fair-share
    partition;
  * a caller could pass another user's id and push a report_ready for a
    document that user does not own, or spread one batch across invented ids to
    claim more than a single client's share of the queue.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import settings

USER_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
VICTIM_ID = "99999999-9999-9999-9999-999999999999"


@pytest.fixture
def captured_jobs(test_client, mock_pool, monkeypatch):
    """Records the client_id each job is created and enqueued with."""
    monkeypatch.setattr(settings, "FEATURE_QUEUE", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_BATCH_PER_MIN", 0)

    created, enqueued = [], []

    async def _create_job(conn, client_id, document_id, doc_length, urgent=False):
        created.append(client_id)
        return uuid.uuid4()

    async def _enqueue(redis_client, job_id, client_id, *a, **kw):
        enqueued.append(client_id)

    monkeypatch.setattr("app.modules.ingestion.router.repo.create_job", _create_job)
    monkeypatch.setattr(
        "app.modules.ingestion.router.repo.create_document",
        AsyncMock(return_value=uuid.uuid4()),
    )
    monkeypatch.setattr("app.modules.ingestion.router.enqueue_job", _enqueue)
    monkeypatch.setattr(
        "app.modules.ingestion.router._blob_upload_file", AsyncMock(return_value="blob://x")
    )
    return created, enqueued


def _files():
    return {"files": ("a.txt", b"hello world", "text/plain")}


@pytest.mark.asyncio
async def test_authenticated_upload_is_keyed_by_the_caller(test_client, captured_jobs):
    """Even with a forged client_id in the body, the caller's own id wins."""
    created, enqueued = captured_jobs
    user = MagicMock()
    user.id = USER_ID

    from app.auth.users import current_user_optional
    from app.main import app

    app.dependency_overrides[current_user_optional] = lambda: user
    try:
        resp = await test_client.post(
            "/api/v1/ingestion/upload/batch",
            files=_files(),
            data={"client_id": VICTIM_ID},
        )
    finally:
        app.dependency_overrides.pop(current_user_optional, None)

    assert resp.status_code == 200
    assert created == [str(USER_ID)], "job was partitioned under the forged id"
    assert enqueued == [str(USER_ID)], "report_ready would go to the forged channel"
    assert VICTIM_ID not in created + enqueued


@pytest.mark.asyncio
async def test_guest_label_is_namespaced_so_it_cannot_impersonate_a_user(
    test_client, captured_jobs
):
    """Guests keep separate partitions (the stress harness needs that) but can
    never land on a real user's id."""
    created, enqueued = captured_jobs

    resp = await test_client.post(
        "/api/v1/ingestion/upload/batch",
        files=_files(),
        data={"client_id": VICTIM_ID},
    )

    assert resp.status_code == 200
    assert created == [f"guest:{VICTIM_ID}"]
    assert VICTIM_ID not in created


@pytest.mark.asyncio
async def test_distinct_guest_labels_stay_distinct_partitions(test_client, captured_jobs):
    """AC-B2 fairness across simulated clients must survive the namespacing."""
    created, _ = captured_jobs

    for label in ("heavy-client", "light-client"):
        await test_client.post(
            "/api/v1/ingestion/upload/batch", files=_files(), data={"client_id": label}
        )

    assert created == ["guest:heavy-client", "guest:light-client"]
    assert len(set(created)) == 2
