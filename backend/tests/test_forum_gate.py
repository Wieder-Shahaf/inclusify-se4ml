"""Epic C foundation — FEATURE_FORUM gate (FR-C9/NFR-X9) + media endpoint."""
import pytest
from unittest.mock import AsyncMock, patch

from app.core.config import settings

AUTH_PATCH = "app.auth.deps.jwt.decode"


def _auth_headers():
    return {"Authorization": "Bearer test-token"}


def _jwt_payload():
    return {"sub": "11111111-1111-1111-1111-111111111111", "role": "user",
            "aud": "fastapi-users:auth"}


@pytest.mark.asyncio
async def test_forum_404_when_flag_off(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", False)
    resp = await test_client.get("/api/v1/forum/media/anything")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_forum_requires_auth_when_flag_on(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    resp = await test_client.get("/api/v1/forum/media/anything")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_media_streams_blob(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    with patch(AUTH_PATCH, return_value=_jwt_payload()), \
         patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)), \
         patch("app.modules.forum.router.blob_storage.get",
               AsyncMock(return_value=b"\x89PNG-bytes")):
        resp = await test_client.get(
            "/api/v1/forum/media/texts/abc123-photo.png", headers=_auth_headers()
        )
    assert resp.status_code == 200
    assert resp.content == b"\x89PNG-bytes"
    assert resp.headers["content-type"] == "image/png"


@pytest.mark.asyncio
async def test_media_404_when_missing(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    with patch(AUTH_PATCH, return_value=_jwt_payload()), \
         patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)), \
         patch("app.modules.forum.router.blob_storage.get", AsyncMock(return_value=None)):
        resp = await test_client.get("/api/v1/forum/media/texts/missing.png",
                                     headers=_auth_headers())
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_config_endpoint_reports_forum_flag(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    resp = await test_client.get("/api/v1/config")
    assert resp.status_code == 200
    assert resp.json()["forum"] is True
