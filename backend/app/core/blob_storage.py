"""Azure Blob Storage client (sync, run in executor for async endpoints).

CONTRACT-BLOB (T-A1.4): `put` / `get` / `delete` are the frozen storage-port
seam over Azure Blob (Azurite locally -> Azure Blob in the cloud, swapped via
AZURE_STORAGE_CONNECTION_STRING). Epic C forum media (T-C1.1, T-C1.4) consumes
this seam directly. `upload_text` / `download_text` / `upload_file_bytes` are
the pre-existing convenience wrappers used by ingestion/analysis/queue — kept
unchanged for backward compatibility, now implemented on top of put/get.
"""
import asyncio
import logging
from typing import Optional

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

from app.core.config import settings

logger = logging.getLogger(__name__)

# The Azure SDK logs full request/response headers at INFO for EVERY blob
# operation (including harmless 409s from content-addressed dedup uploads),
# drowning the worker/backend logs. Warnings and errors still come through.
logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(logging.WARNING)


def _get_client():
    from azure.storage.blob import BlobServiceClient
    return BlobServiceClient.from_connection_string(settings.AZURE_STORAGE_CONNECTION_STRING)


def _ensure_container_sync() -> None:
    client = _get_client()
    container = client.get_container_client(settings.AZURE_STORAGE_CONTAINER)
    try:
        container.create_container()
        logger.info("Blob container created: %s", settings.AZURE_STORAGE_CONTAINER)
    except Exception:
        logger.info("Blob container ready: %s", settings.AZURE_STORAGE_CONTAINER)


async def ensure_container() -> None:
    if not settings.AZURE_STORAGE_CONNECTION_STRING:
        logger.warning("AZURE_STORAGE_CONNECTION_STRING not set — blob storage disabled")
        return
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _ensure_container_sync)
    except Exception as e:
        logger.warning("Blob storage init failed: %s", e)


def _parse_ref(ref: str) -> tuple[str, str]:
    """Split a `blob://{container}/{blob_name}` ref into (container, blob_name)."""
    rest = ref.split("blob://", 1)[-1]
    container, _, blob_name = rest.partition("/")
    return container, blob_name


def _put_sync(blob_name: str, data: bytes, overwrite: bool) -> str:
    client = _get_client()
    blob = client.get_blob_client(container=settings.AZURE_STORAGE_CONTAINER, blob=blob_name)
    try:
        blob.upload_blob(data, overwrite=overwrite)
        logger.info("Blob uploaded: %s size_bytes=%d", blob_name, len(data))
    except ResourceExistsError:
        logger.debug("Blob already exists, skipping upload: %s", blob_name)
    except ResourceNotFoundError:
        logger.warning("Container missing — recreating and retrying: %s", settings.AZURE_STORAGE_CONTAINER)
        _ensure_container_sync()
        blob.upload_blob(data, overwrite=overwrite)
        logger.info("Blob uploaded (after container recreate): %s size_bytes=%d", blob_name, len(data))
    return f"blob://{settings.AZURE_STORAGE_CONTAINER}/{blob_name}"


async def put(blob_name: str, data: bytes, overwrite: bool = False) -> Optional[str]:
    """Upload raw bytes under `blob_name`.

    Returns the storage ref (`blob://{container}/{blob_name}`) on success, or
    None when storage is unconfigured or the upload fails — never raises, so
    callers degrade gracefully (matches the rest of this module).
    """
    if not settings.AZURE_STORAGE_CONNECTION_STRING:
        return None
    try:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _put_sync, blob_name, data, overwrite)
    except Exception as e:
        logger.warning("Blob put failed for %s: %s", blob_name, e)
        return None


def _get_sync(ref: str) -> bytes:
    container, blob_name = _parse_ref(ref)
    client = _get_client()
    blob = client.get_blob_client(container=container, blob=blob_name)
    return blob.download_blob().readall()


async def get(ref: Optional[str]) -> Optional[bytes]:
    """Download raw bytes previously stored via put(). Returns None on miss,
    unconfigured storage, or failure."""
    if not ref or not settings.AZURE_STORAGE_CONNECTION_STRING:
        return None
    try:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _get_sync, ref)
    except Exception as e:
        logger.warning("Blob get failed for %s: %s", ref, e)
        return None


def _delete_sync(ref: str) -> None:
    container, blob_name = _parse_ref(ref)
    client = _get_client()
    blob = client.get_blob_client(container=container, blob=blob_name)
    blob.delete_blob()


async def delete(ref: Optional[str]) -> bool:
    """Delete the blob at `ref`. Returns True on success, False on miss,
    unconfigured storage, or failure — never raises."""
    if not ref or not settings.AZURE_STORAGE_CONNECTION_STRING:
        return False
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _delete_sync, ref)
        return True
    except ResourceNotFoundError:
        logger.debug("Blob delete: already gone: %s", ref)
        return False
    except Exception as e:
        logger.warning("Blob delete failed for %s: %s", ref, e)
        return False


async def upload_text(sha256: str, text: str) -> Optional[str]:
    return await put(f"{sha256}.txt", text.encode("utf-8"))


async def download_text(ref: Optional[str]) -> Optional[str]:
    """Download text previously stored via upload_text(). Returns None on miss."""
    data = await get(ref)
    return data.decode("utf-8") if data is not None else None


def _report_ref(run_id: str) -> str:
    return f"blob://{settings.AZURE_STORAGE_CONTAINER}/reports/{run_id}.pdf"


async def upload_report(run_id: str, data: bytes) -> Optional[str]:
    """Store a generated report PDF at reports/{run_id}.pdf.

    Overwrite allowed: re-uploading a report for the same run replaces it."""
    return await put(f"reports/{run_id}.pdf", data, overwrite=True)


async def download_report(run_id: str) -> Optional[bytes]:
    """Fetch a stored report PDF. Returns None on miss or unconfigured storage."""
    return await get(_report_ref(run_id))


async def upload_file_bytes(sha256: str, filename: str, data: bytes) -> Optional[str]:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return await put(f"files/{sha256}.{ext}", data)
