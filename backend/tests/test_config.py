"""Tests for GET /api/v1/config (NFR-X9 capability check)."""
import logging

import pytest

from app.core.config import settings, Settings


class TestJwtSecretGuard:
    """C1: empty/published-default JWT_SECRET hard-fails startup; a merely
    short secret only warns (the live course VM's secret length is unknown)."""

    @pytest.mark.parametrize("weak", ["", "dev-secret-change-in-production", "ci-secret-change-in-production"])
    def test_rejects_weak_secrets(self, weak):
        with pytest.raises(RuntimeError):
            Settings(JWT_SECRET=weak)

    def test_accepts_a_short_but_non_default_secret(self, caplog):
        with caplog.at_level(logging.WARNING):
            s = Settings(JWT_SECRET="short-secret")
        assert s.JWT_SECRET == "short-secret"
        assert any("JWT_SECRET" in r.message for r in caplog.records)

    def test_accepts_a_long_secret_without_warning(self, caplog):
        Settings(JWT_SECRET="x" * 48)
        assert not any("JWT_SECRET" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_config_returns_default_flags(test_client):
    resp = await test_client.get("/api/v1/config")
    assert resp.status_code == 200
    assert resp.json() == {"queue": True, "forum": True}


@pytest.mark.asyncio
async def test_config_reflects_overridden_flags(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_QUEUE", False)
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    resp = await test_client.get("/api/v1/config")
    assert resp.json() == {"queue": False, "forum": True}
