"""Unit tests for the Azure Blob storage port (CONTRACT-BLOB, T-A1.4).

Mocks the azure-storage-blob client the same way other tests mock external
services (monkeypatch, no live infra) — see test_semaphore.py / test_tasks.py.
"""
from unittest.mock import MagicMock

import pytest
from azure.core.exceptions import ResourceNotFoundError

from app.core import blob_storage
from app.core.config import settings


@pytest.fixture(autouse=True)
def _configured_storage(monkeypatch):
    """Give every test a connection string so put/get/delete run their real
    logic against a mocked client instead of short-circuiting to None/False."""
    monkeypatch.setattr(settings, "AZURE_STORAGE_CONNECTION_STRING", "UseDevelopmentStorage=true")
    monkeypatch.setattr(settings, "AZURE_STORAGE_CONTAINER", "texts")


def _mock_service_client(blob_client):
    service = MagicMock()
    service.get_blob_client.return_value = blob_client
    return service


@pytest.mark.asyncio
async def test_put_uploads_and_returns_ref(monkeypatch):
    blob_client = MagicMock()
    monkeypatch.setattr(blob_storage, "_get_client", lambda: _mock_service_client(blob_client))

    ref = await blob_storage.put("hello.txt", b"hello world")

    assert ref == "blob://texts/hello.txt"
    blob_client.upload_blob.assert_called_once_with(b"hello world", overwrite=False)


@pytest.mark.asyncio
async def test_get_downloads_bytes(monkeypatch):
    blob_client = MagicMock()
    blob_client.download_blob.return_value.readall.return_value = b"hello world"
    monkeypatch.setattr(blob_storage, "_get_client", lambda: _mock_service_client(blob_client))

    data = await blob_storage.get("blob://texts/hello.txt")

    assert data == b"hello world"


@pytest.mark.asyncio
async def test_delete_removes_blob(monkeypatch):
    blob_client = MagicMock()
    monkeypatch.setattr(blob_storage, "_get_client", lambda: _mock_service_client(blob_client))

    ok = await blob_storage.delete("blob://texts/hello.txt")

    assert ok is True
    blob_client.delete_blob.assert_called_once()


@pytest.mark.asyncio
async def test_delete_returns_false_when_blob_missing(monkeypatch):
    blob_client = MagicMock()
    blob_client.delete_blob.side_effect = ResourceNotFoundError("gone")
    monkeypatch.setattr(blob_storage, "_get_client", lambda: _mock_service_client(blob_client))

    assert await blob_storage.delete("blob://texts/missing.txt") is False


@pytest.mark.asyncio
async def test_put_returns_none_when_storage_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "AZURE_STORAGE_CONNECTION_STRING", "")
    assert await blob_storage.put("x.txt", b"data") is None


@pytest.mark.asyncio
async def test_get_returns_none_when_storage_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "AZURE_STORAGE_CONNECTION_STRING", "")
    assert await blob_storage.get("blob://texts/x.txt") is None


@pytest.mark.asyncio
async def test_delete_returns_false_when_storage_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "AZURE_STORAGE_CONNECTION_STRING", "")
    assert await blob_storage.delete("blob://texts/x.txt") is False


@pytest.mark.asyncio
async def test_get_returns_none_on_missing_ref():
    assert await blob_storage.get(None) is None


# ---------------------------------------------------------------------------
# Backward compatibility: existing consumers (ingestion, analysis, queue)
# call upload_text / download_text / upload_file_bytes — verify they still
# behave the same now that they delegate to put/get.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_upload_text_and_download_text_round_trip(monkeypatch):
    store: dict[str, bytes] = {}

    def fake_put_sync(blob_name, data, overwrite):
        store[blob_name] = data
        return f"blob://texts/{blob_name}"

    def fake_get_sync(ref):
        _, blob_name = blob_storage._parse_ref(ref)
        return store[blob_name]

    monkeypatch.setattr(blob_storage, "_put_sync", fake_put_sync)
    monkeypatch.setattr(blob_storage, "_get_sync", fake_get_sync)

    ref = await blob_storage.upload_text("abc123", "hello")
    assert ref == "blob://texts/abc123.txt"

    text = await blob_storage.download_text(ref)
    assert text == "hello"


@pytest.mark.asyncio
async def test_upload_file_bytes_namespaces_under_files(monkeypatch):
    captured = {}

    def fake_put_sync(blob_name, data, overwrite):
        captured["blob_name"] = blob_name
        captured["data"] = data
        return f"blob://texts/{blob_name}"

    monkeypatch.setattr(blob_storage, "_put_sync", fake_put_sync)

    ref = await blob_storage.upload_file_bytes("abc123", "report.pdf", b"%PDF-1.4")

    assert captured["blob_name"] == "files/abc123.pdf"
    assert captured["data"] == b"%PDF-1.4"
    assert ref == "blob://texts/files/abc123.pdf"


@pytest.mark.asyncio
async def test_download_text_returns_none_for_missing_ref():
    assert await blob_storage.download_text(None) is None
