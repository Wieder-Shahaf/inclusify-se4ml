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


# H1: only refs shaped exactly like upload_file_bytes()'s output
# (blob://{container}/files/{sha256}.{ext}) reach blob_storage.get — anything
# else (another container, reports/, a made-up path) 404s before the lookup.
_VALID_REF = f"blob://{settings.AZURE_STORAGE_CONTAINER}/files/{'a' * 64}.png"


@pytest.mark.asyncio
async def test_media_streams_blob(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    with patch(AUTH_PATCH, return_value=_jwt_payload()), \
         patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)), \
         patch("app.modules.forum.router.blob_storage.get",
               AsyncMock(return_value=b"\x89PNG-bytes")):
        resp = await test_client.get(
            f"/api/v1/forum/media/{_VALID_REF}", headers=_auth_headers()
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
        resp = await test_client.get(f"/api/v1/forum/media/{_VALID_REF}",
                                     headers=_auth_headers())
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_media_404_for_ref_outside_files_prefix(test_client, monkeypatch):
    """H1: a ref pointing outside files/{sha256}.{ext} (e.g. a report PDF, a
    foreign container, or a document text ref) 404s without ever calling
    blob_storage.get — this route is pinned to forum-upload media only."""
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    with patch(AUTH_PATCH, return_value=_jwt_payload()), \
         patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)), \
         patch("app.modules.forum.router.blob_storage.get",
               AsyncMock(return_value=b"should not be reached")) as mock_get:
        resp = await test_client.get(
            f"/api/v1/forum/media/blob://{settings.AZURE_STORAGE_CONTAINER}/reports/some-run-id.pdf",
            headers=_auth_headers(),
        )
    assert resp.status_code == 404
    mock_get.assert_not_awaited()


@pytest.mark.asyncio
async def test_config_endpoint_reports_forum_flag(test_client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    resp = await test_client.get("/api/v1/config")
    assert resp.status_code == 200
    assert resp.json()["forum"] is True
