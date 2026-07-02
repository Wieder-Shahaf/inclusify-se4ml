"""Tests for GET /api/v1/config (NFR-X9 capability check)."""
import pytest

from app.core.config import settings


@pytest.mark.asyncio
async def test_config_returns_default_flags(test_client):
    resp = await test_client.get("/api/v1/config")
    assert resp.status_code == 200
    assert resp.json() == {"queue": True, "forum": False}


@pytest.mark.asyncio
async def test_config_reflects_overridden_flags(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_QUEUE", False)
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    resp = await test_client.get("/api/v1/config")
    assert resp.json() == {"queue": False, "forum": True}
