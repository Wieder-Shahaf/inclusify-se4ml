"""
Tests for T-A4.2 — citation persistence + read-back plumbing (AC-A3).

Covers:
- _persist_results: cited issue → guideline_sources resolved, suggestion linked
- _persist_results: two issues sharing a citation → source resolved once (cache)
- _persist_results: uncited issue → suggestion written with source_id=None
- get_or_create_guideline_source: returns existing row without inserting;
  inserts when missing
- MockLLM provider issues carry citation=None (default provider → unverified)
"""
import pytest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from app.modules.analysis.router import Citation, Issue


# ─── Helpers (same shape as test_guest_persistence) ─────────────────────────

def _make_pool(conn):
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = ctx
    return pool


def _make_conn():
    txn_ctx = MagicMock()
    txn_ctx.__aenter__ = AsyncMock(return_value=None)
    txn_ctx.__aexit__ = AsyncMock(return_value=None)
    conn = MagicMock()
    conn.transaction.return_value = txn_ctx
    return conn


def _make_request(pool):
    state = MagicMock()
    state.db_pool = pool
    app = MagicMock()
    app.state = state
    request = MagicMock()
    request.app = app
    return request


_GUIDE = Citation(name="APA inclusive language guide", url="https://apa.example/guide", publisher="APA")


def _make_issue(phrase="homosexual", suggestion="gay", citation=None, start=0):
    return Issue(
        flagged_text=phrase,
        severity="outdated",
        type="Outdated Terminology",
        description="Test explanation",
        suggestion=suggestion,
        phrase=phrase,
        start=start,
        end=start + len(phrase),
        confidence=0.9,
        citation=citation,
    )


async def _run_persist(issues, mock_repo):
    conn = _make_conn()
    request = _make_request(_make_pool(conn))
    mock_repo.create_document = AsyncMock(return_value=uuid.uuid4())
    mock_repo.create_run = AsyncMock(return_value=uuid.uuid4())
    mock_repo.insert_finding = AsyncMock(return_value=uuid.uuid4())
    mock_repo.insert_suggestion = AsyncMock()
    mock_repo.get_or_create_guideline_source = AsyncMock(return_value=uuid.uuid4())
    mock_repo.finish_run = AsyncMock()

    from app.modules.analysis.router import _persist_results
    await _persist_results(
        request=request,
        user=None,
        text="The homosexual patient.",
        language="en",
        private_mode=False,
        analysis_mode="llm",
        issues=issues,
        runtime_ms=100,
    )
    return mock_repo


# ─── _persist_results: citation write path ──────────────────────────────────

@pytest.mark.asyncio
async def test_cited_issue_links_suggestion_to_source():
    with patch("app.modules.analysis.router.repo") as mock_repo:
        await _run_persist([_make_issue(citation=_GUIDE)], mock_repo)

    mock_repo.get_or_create_guideline_source.assert_called_once()
    kwargs = mock_repo.get_or_create_guideline_source.call_args.kwargs
    assert kwargs["name"] == _GUIDE.name
    assert kwargs["url"] == _GUIDE.url
    assert kwargs["publisher"] == _GUIDE.publisher

    source_id = mock_repo.get_or_create_guideline_source.return_value
    assert mock_repo.insert_suggestion.call_args.kwargs["source_id"] == source_id


@pytest.mark.asyncio
async def test_shared_citation_resolved_once():
    issues = [
        _make_issue(citation=_GUIDE, start=0),
        _make_issue(phrase="transgendered", suggestion="transgender", citation=_GUIDE, start=30),
    ]
    with patch("app.modules.analysis.router.repo") as mock_repo:
        await _run_persist(issues, mock_repo)

    mock_repo.get_or_create_guideline_source.assert_called_once()
    assert mock_repo.insert_suggestion.call_count == 2


@pytest.mark.asyncio
async def test_uncited_issue_writes_null_source():
    with patch("app.modules.analysis.router.repo") as mock_repo:
        await _run_persist([_make_issue(citation=None)], mock_repo)

    mock_repo.get_or_create_guideline_source.assert_not_called()
    assert mock_repo.insert_suggestion.call_args.kwargs["source_id"] is None


# ─── get_or_create_guideline_source ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_or_create_returns_existing_source():
    from app.db import repository as repo

    existing_id = uuid.uuid4()
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"source_id": existing_id})

    source_id = await repo.get_or_create_guideline_source(conn, name="Guide", url="https://g")
    assert source_id == existing_id
    conn.fetchrow.assert_called_once()  # SELECT only, no INSERT


@pytest.mark.asyncio
async def test_get_or_create_inserts_when_missing():
    from app.db import repository as repo

    new_id = uuid.uuid4()
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=[None, {"source_id": new_id}])

    source_id = await repo.get_or_create_guideline_source(
        conn, name="Guide", publisher="Pub", url="https://g"
    )
    assert source_id == new_id
    assert conn.fetchrow.call_count == 2
    insert_sql = conn.fetchrow.call_args_list[1].args[0]
    assert "INSERT INTO guideline_sources" in insert_sql


# ─── Default providers supply no citation → unverified ──────────────────────

@pytest.mark.asyncio
async def test_mock_provider_issues_are_uncited():
    from app.modules.analysis.provider import MockLLMProvider

    issues, _, _ = await MockLLMProvider().analyze("They asked about my sexual preference.")
    assert issues, "mock should flag the fixture phrase"
    assert all(i.citation is None for i in issues)
