"""
Integration tests for GET /api/v1/documents — personal dashboard (T-A2.2).

Proves AC-A2: a logged-in user sees only their own documents/reports, and an
unauthenticated caller is rejected. Follows the mock-asyncpg-pool pattern
used across the repo (see conftest.py / test_guest_persistence.py) — no real
DB. Ownership is exercised via app.dependency_overrides on the same
current_active_user singleton the router depends on.
"""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient, ASGITransport

from app.auth.users import current_active_user
from app.main import app


def _make_user(uid):
    user = MagicMock()
    user.id = uid
    return user


def _doc_row(document_id):
    return {
        "document_id": document_id,
        "original_filename": "essay.pdf",
        "title": None,
        "input_type": "pdf",
        "language": "en",
        "detected_language": "en",
        "page_count": 3,
        "created_at": datetime.now(timezone.utc),
    }


def _run_row(document_id, status="succeeded"):
    return {
        "run_id": uuid.uuid4(),
        "document_id": document_id,
        "status": status,
        "started_at": datetime.now(timezone.utc),
        "finished_at": datetime.now(timezone.utc),
        "findings_count": 2,
    }


def _make_pool(doc_rows, run_rows):
    """asyncpg pool whose conn.fetch() returns doc_rows then run_rows, in
    the order the router issues them (documents, then their runs)."""
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=[doc_rows, run_rows])

    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=None)

    pool = MagicMock()
    pool.acquire.return_value = ctx
    return pool, conn


@pytest.fixture(autouse=True)
def _reset_state():
    yield
    app.dependency_overrides.pop(current_active_user, None)
    app.state.db_pool = None


class TestDocumentsRBAC:
    """AC-A2: per-user isolation on GET /api/v1/documents."""

    @pytest.mark.asyncio
    async def test_user_sees_their_own_documents(self):
        user_a = uuid.uuid4()
        doc_a_id = uuid.uuid4()
        pool, conn = _make_pool([_doc_row(doc_a_id)], [_run_row(doc_a_id)])

        app.state.db_pool = pool
        app.dependency_overrides[current_active_user] = lambda: _make_user(user_a)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/documents")

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["documents"][0]["document_id"] == str(doc_a_id)
        assert body["documents"][0]["status"] == "succeeded"
        assert len(body["documents"][0]["reports"]) == 1

        # Ownership is enforced server-side: the documents query is bound to
        # user_a's id, not anything supplied by the client (there is no such
        # parameter on this route at all).
        _query, *params = conn.fetch.call_args_list[0].args
        assert user_a in params

    @pytest.mark.asyncio
    async def test_other_user_never_sees_user_as_documents(self):
        """User B's own request is independently scoped to their own id —
        the same endpoint, hit as a different user, returns none of A's
        documents (the DB layer filters by B's id, not A's)."""
        user_b = uuid.uuid4()
        pool, conn = _make_pool([], [])  # nothing in the DB for user_b's id

        app.state.db_pool = pool
        app.dependency_overrides[current_active_user] = lambda: _make_user(user_b)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/documents")

        assert response.status_code == 200
        body = response.json()
        assert body["documents"] == []
        assert body["total"] == 0

        _query, *params = conn.fetch.call_args_list[0].args
        assert user_b in params

    @pytest.mark.asyncio
    async def test_document_with_no_reports_has_null_status(self):
        """A document with no analysis_runs yet reports status=None — the
        generic seam T-B1.2 will re-source from analysis_jobs.status."""
        user = uuid.uuid4()
        doc_id = uuid.uuid4()
        pool, _conn = _make_pool([_doc_row(doc_id)], [])

        app.state.db_pool = pool
        app.dependency_overrides[current_active_user] = lambda: _make_user(user)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/documents")

        assert response.status_code == 200
        doc = response.json()["documents"][0]
        assert doc["status"] is None
        assert doc["reports"] == []

    @pytest.mark.asyncio
    async def test_unauthenticated_request_returns_401(self):
        """No token, no override — the real current_active_user dependency
        rejects the request before any DB query runs."""
        app.state.db_pool = MagicMock()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/documents")

        assert response.status_code == 401
