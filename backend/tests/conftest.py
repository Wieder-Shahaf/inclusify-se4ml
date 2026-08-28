import os
# C1: config.py hard-fails on short-known-default secrets — a real-looking
# 48-char literal is fine here, it's test-only and never a live secret.
os.environ.setdefault("JWT_SECRET", "MeSCtFGicG+gC44HNTnrCEaDI9lqqf5aH/t8JdlmZOZcJgs2")

# Guard against accidentally hitting a real Postgres during a test run. The
# app-data tables (documents, forum_posts, ...) are mocked via the pool
# fixtures below, but the FastAPI-Users auth engine (app/auth/users.py) reads
# settings.DATABASE_URL directly and, if unset, auto-constructs one from
# PGHOST/PGUSER/... (app/core/config.py's construct_database_url). Running
# pytest from a shell/container that has those PG* vars exported (e.g. inside
# the dev compose stack, which sets PGHOST=postgres for the app itself) makes
# every test that imports app.main bind that engine to the REAL dev database
# on first import — and test_auth.py/test_oauth.py/test_password_reset.py's
# own per-file DATABASE_URL overrides arrive too late to matter, since the
# engine is a module-level singleton created once. The real DB then refuses
# `Base.metadata.drop_all()` (DependentObjectsStillExistError: other real
# tables FK-reference `users`), surfacing as 25 unrelated-looking ERRORs only
# when the full suite runs in that environment — never in CI, which has no
# PGHOST. setdefault (not a plain assignment) so an explicit DATABASE_URL
# from the environment or a specific test module still wins.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./_test_default.db")

# Same singleton-timing problem, different setting: settings.FRONTEND_URL feeds
# OAuth callback redirects, and test_oauth.py's own module-level override
# ("http://localhost:3000") arrives too late once an earlier-collected test
# file has already imported app.core.config and frozen the ambient value —
# which, inside the dev compose stack, is FRONTEND_URL=http://localhost (no
# port; that's the real nginx-fronted URL). Unlike DATABASE_URL above, the
# dev stack sets FRONTEND_URL directly (not assembled from other vars), so
# it's already present in os.environ by the time this module runs and
# setdefault would be a no-op — plain assignment is required to actually
# override it. Tests must never depend on the ambient deployment's frontend
# URL, so this always wins.
os.environ["FRONTEND_URL"] = "http://localhost:3000"

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock

# Configure pytest-asyncio
pytest_plugins = ('pytest_asyncio',)


@pytest.fixture
def mock_pool():
    """Create a mock asyncpg pool for testing without real DB.

    Supports admin endpoints by returning proper mock data for:
    - Analytics KPIs (fetchval returns int counts)
    - Paginated lists (fetch returns list of dicts)
    """
    pool = MagicMock()
    pool.get_size.return_value = 5
    pool.get_idle_size.return_value = 3
    pool.get_min_size.return_value = 2
    pool.get_max_size.return_value = 10

    # Mock connection context manager
    mock_conn = MagicMock()

    # fetchval returns count values for analytics queries
    mock_conn.fetchval = AsyncMock(return_value=0)

    # fetch returns empty list by default for paginated queries
    mock_conn.fetch = AsyncMock(return_value=[])

    async_ctx = MagicMock()
    async_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    async_ctx.__aexit__ = AsyncMock(return_value=None)
    pool.acquire.return_value = async_ctx

    return pool


@pytest_asyncio.fixture
async def test_client(mock_pool):
    """Create test client with mocked DB pool"""
    from app.main import app

    # Inject mock pool
    app.state.db_pool = mock_pool

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# vLLM mock fixtures for Phase 03 LLM integration tests
@pytest.fixture
def mock_vllm_response():
    """Mock successful vLLM chat completions response."""
    return {
        "id": "test-id",
        "object": "chat.completion",
        "created": 1234567890,
        "model": "inclusify",
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": '{"category": "Pathologizing Language", "severity": "Biased", "explanation": "Test explanation"}'
            },
            "finish_reason": "stop"
        }],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}
    }


@pytest.fixture
def mock_vllm_timeout_response():
    """Mock vLLM timeout scenario."""
    import httpx
    return httpx.TimeoutException("Connection timed out")


@pytest.fixture
def sample_text_english():
    """Sample English text for testing."""
    return "The homosexual lifestyle is a choice. Gender identity disorder requires treatment."


@pytest.fixture
def sample_text_hebrew():
    """Sample Hebrew text for testing."""
    return "הומוסקסואליות היא מחלה. סטיית מין דורשת טיפול."


# Google OAuth mock fixtures for Phase 05.5
@pytest.fixture
def mock_google_oauth_response():
    """Mock successful Google OAuth token exchange response."""
    return {
        "access_token": "mock-google-access-token",
        "token_type": "Bearer",
        "expires_in": 3600,
        "id_token": "mock-id-token",
    }


@pytest.fixture
def mock_google_user_info():
    """Mock Google user info response (from id_token or userinfo endpoint)."""
    return {
        "sub": "google-user-id-12345",
        "email": "oauthuser@gmail.com",
        "email_verified": True,
        "name": "OAuth Test User",
        "picture": "https://example.com/photo.jpg",
    }


@pytest.fixture
def mock_google_oauth_error():
    """Mock Google OAuth error response."""
    return {
        "error": "access_denied",
        "error_description": "User denied access",
    }
