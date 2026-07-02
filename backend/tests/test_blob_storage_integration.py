"""Integration test for the Azure Blob storage port against a live Azurite
instance (AC-A6: uploads round-trip through the Blob adapter).

Skipped automatically when Azurite is unreachable — mirrors the pattern in
test_vllm_integration.py for live-service tests excluded from plain CI runs.

Run manually against the repo's Azurite (or a throwaway container):
    AZURE_STORAGE_CONNECTION_STRING="DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10010/devstoreaccount1;" \
      pytest tests/test_blob_storage_integration.py -v
"""
import pytest

from app.core.config import settings


def _azurite_is_reachable() -> bool:
    if not settings.AZURE_STORAGE_CONNECTION_STRING:
        return False
    try:
        from azure.storage.blob import BlobServiceClient

        client = BlobServiceClient.from_connection_string(settings.AZURE_STORAGE_CONNECTION_STRING)
        client.get_service_properties()
        return True
    except Exception:
        return False


_azurite_available = _azurite_is_reachable()

pytestmark = pytest.mark.skipif(
    not _azurite_available,
    reason="Azurite is not reachable — skipping blob storage integration test",
)


@pytest.mark.asyncio
async def test_put_get_delete_round_trip_against_azurite():
    from app.core import blob_storage

    ref = await blob_storage.put("integration-test/roundtrip.txt", b"hello azurite", overwrite=True)
    assert ref is not None

    data = await blob_storage.get(ref)
    assert data == b"hello azurite"

    assert await blob_storage.delete(ref) is True
    assert await blob_storage.get(ref) is None


@pytest.mark.asyncio
async def test_upload_text_download_text_round_trip_against_azurite():
    from app.core import blob_storage

    ref = await blob_storage.upload_text("integration-test-sha", "some extracted document text")
    assert ref is not None

    text = await blob_storage.download_text(ref)
    assert text == "some extracted document text"

    await blob_storage.delete(ref)
