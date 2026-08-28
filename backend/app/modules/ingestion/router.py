"""Document upload endpoint with Docling-based text extraction.

Supports PDF, DOCX, PPTX, and TXT formats.
Uses subprocess isolation to protect the API server from memory exhaustion.
"""

import asyncio
import hashlib
import logging
import time
from typing import Optional

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request, Depends
from app.auth.users import current_user_optional
from app.core.config import settings
from app.core.ratelimit import check_rate_limit, client_ip, rl_key
from app.db.models import User
from app.modules.ingestion.service import parse_document_async
from app.modules.ingestion.schemas import UploadResponse, BatchUploadResponse, JobCreated, SkippedFile
from app.core.blob_storage import upload_file_bytes as _blob_upload_file
from app.core.deps import require_feature
from app.core.logging_config import bind_log_context
from app.core.telemetry.propagation import SPAN_QUEUE_ENQUEUE, inject_traceparent, tracer
from app.core.telemetry.queue_metrics import record_enqueue
from app.db import repository as repo
from app.modules.queue.scheduling_index import enqueue_job

logger = logging.getLogger(__name__)

router = APIRouter()

# 50MB size limit (prevent DoS)
MAX_FILE_SIZE = 50 * 1024 * 1024

# H4: per-IP cap on the guest-reachable, Docling-parsing /upload endpoint.
_UPLOAD_RATE_LIMIT = 30
_UPLOAD_RATE_WINDOW = 60

# Limit concurrent Docling parses to prevent OOM and CPU starvation under load.
MAX_CONCURRENT_PARSES = 2
parse_semaphore = asyncio.Semaphore(MAX_CONCURRENT_PARSES)

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",  # DOCX
    "application/vnd.openxmlformats-officedocument.presentationml.presentation", # PPTX
    "text/plain" # TXT
}

# content-type → documents.input_type (CHECK IN ('pdf','docx','pptx','txt'))
_INPUT_TYPE = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "text/plain": "txt",
}

@router.post("/upload", response_model=UploadResponse)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    private_mode: bool = Form(False),
    # Guests are intentional here (baseline behavior, no auth wall on upload) —
    # the per-IP rate limit below is the guard against abuse, not a login gate.
    # (No current_user param: this endpoint doesn't attribute/persist anything,
    # unlike /upload/batch below — a DB lookup here would be pure waste.)
):
    """
    Upload a document (PDF, DOCX, PPTX, TXT) and extract text using Docling.

    When private_mode is true, the original file is NOT stored in blob
    storage — extraction happens in memory only, honoring the product's
    "no storage in private mode" promise.
    """
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)
    await check_rate_limit(redis_client, rl_key("upload", client_ip(request)), _UPLOAD_RATE_LIMIT, _UPLOAD_RATE_WINDOW)

    filename = file.filename or "unknown.ext"
    logger.info("Upload started: filename=%s content_type=%s", filename, file.content_type)

    if file.content_type not in ALLOWED_CONTENT_TYPES:
        logger.warning("Upload rejected: unsupported content_type=%s filename=%s", file.content_type, filename)
        raise HTTPException(status_code=400, detail="Unsupported file format. Please upload PDF, DOCX, PPTX, or TXT.")

    file_bytes = await file.read()
    file_size = len(file_bytes)
    logger.info("Upload validated: filename=%s size_bytes=%d", filename, file_size)

    # Enforce size limit
    if file_size > MAX_FILE_SIZE:
        logger.warning("Upload rejected: file too large size_bytes=%d filename=%s", file_size, filename)
        raise HTTPException(status_code=400, detail="File too large (50MB limit)")

    logger.info("Document parsing started: filename=%s", filename)

    async with parse_semaphore:
        result = await parse_document_async(file_bytes, filename)

    if "error" in result:
        logger.error("Document parsing failed: filename=%s error=%s", filename, result["error"])
        raise HTTPException(status_code=400, detail=result["error"])

    text_length = len(result["text"])
    logger.info(
        "Document parsing succeeded: filename=%s pages=%d text_length=%d",
        filename, result["page_count"], text_length,
    )

    # A "successful" parse with no text means the PDF has no text layer
    # (scanned/photographed pages — OCR is disabled in the pipeline). Fail
    # here with a clear message instead of letting /analyze 422 on empty text.
    if not result["text"].strip():
        logger.warning("No extractable text: filename=%s pages=%d — likely a scanned PDF", filename, result["page_count"])
        raise HTTPException(
            status_code=422,
            detail="No extractable text found. This document appears to contain scanned images without a text layer.",
        )

    # Private mode: never persist the original file — the user asked for no storage.
    if private_mode:
        logger.info("Private mode upload: skipping blob storage for filename=%s", filename)
        file_storage_ref = None
    else:
        file_sha256 = hashlib.sha256(file_bytes).hexdigest()
        file_storage_ref = await _blob_upload_file(file_sha256, filename, file_bytes)

    return UploadResponse(
        filename=filename,
        content_type=file.content_type,
        page_count=result["page_count"],
        text_preview=result["text"][:500] + "..." if text_length > 500 else result["text"],
        full_text=result["text"],
        full_text_length=text_length,
        title=result.get("title"),
        author=result.get("author"),
        detected_language=result.get("detected_language"),
        file_storage_ref=file_storage_ref,
        chunks=result.get("chunks"),
        bbox_annotations=result.get("bbox_annotations"),
        page_sizes=result.get("page_sizes"),
        markdown_text=result.get("markdown_text"),
    )


@router.post(
    "/upload/batch",
    response_model=BatchUploadResponse,
    dependencies=[Depends(require_feature("queue"))],
)
async def upload_batch(
    request: Request,
    files: list[UploadFile] = File(...),
    client_id: str = Form("anonymous"),
    urgent: bool = Form(False),
    current_user: Optional[User] = Depends(current_user_optional),
):
    """Queue intake (CONTRACT-JOBS): accept N documents → create N queued
    analysis_jobs (one per document). Extraction is synchronous here (needed for
    doc_length / SJF); the slow LLM analysis is done later by the worker (Epic B).

    The synchronous single-file /upload is unchanged. Queued jobs are persisted
    (private_mode does not apply — the worker must re-read the text later).

    T-B1.2: documents are attributed to the authenticated caller (same
    current_user_optional pattern as /analyze) so each lands in the owner's
    personal area (GET /api/v1/documents, AC-B4). Guests fall back to
    user_id=NULL, same as the baseline analyze path.
    """
    # T-B1.2 hardening: the partition key is DERIVED, never trusted.
    #
    # client_id is both the weighted-fair-queue partition key and the WebSocket
    # channel report_ready is published to. Reading it straight off the form was
    # wrong twice over:
    #   - the web client never sends one, so every real upload fell back to
    #     "anonymous". report_ready was published to a channel nobody listens
    #     on (verified: an authenticated upload ran to `done` with no event on
    #     the uploader's own socket), and every signed-in user shared a single
    #     fair-share partition -- exactly the separation AC-B2 exists to give.
    #   - a caller could pass somebody else's user id and push a report_ready
    #     for a document that user does not own, or spread one batch across
    #     invented ids to claim more than a single client's share.
    #
    # Authenticated callers are keyed by their own id. Guests keep the supplied
    # label -- the queue-stress harness simulates many clients that way -- but
    # namespaced, so a guest label can never collide with a real user's id.
    if current_user:
        client_id = str(current_user.id)
    else:
        client_id = f"guest:{(client_id or '').strip() or 'anonymous'}"

    bind_log_context(
        user_id=current_user.id if current_user else None, client_id=client_id
    )
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Queue unavailable: no database connection.")
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)

    # H4: per-IP cap, 0 disables it (the CI queue-stress test hammers this
    # endpoint from one IP by design and sets RATE_LIMIT_BATCH_PER_MIN=0).
    if settings.RATE_LIMIT_BATCH_PER_MIN > 0:
        await check_rate_limit(
            redis_client, rl_key("upload_batch", client_ip(request)), settings.RATE_LIMIT_BATCH_PER_MIN, 60
        )

    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    # FAST intake: store the raw file + create a queued job per document WITHOUT
    # extracting — Docling extraction is slow and is now done by the worker
    # (process_analysis) so the documents appear in My Analyses as `queued`
    # IMMEDIATELY. Only cheap validation (type/size) can skip a file here; a
    # per-file failure never aborts the batch. doc_length uses the file size as
    # the SJF proxy (text length isn't known until the worker extracts).
    jobs: list[JobCreated] = []
    skipped: list[SkippedFile] = []
    for file in files:
        filename = file.filename or "unknown.ext"
        try:
            if file.content_type not in ALLOWED_CONTENT_TYPES:
                raise ValueError("unsupported file format")
            data = await file.read()
            if len(data) > MAX_FILE_SIZE:
                raise ValueError("file too large (50MB limit)")

            # Persist the RAW file so the worker can extract text from it later.
            file_sha = hashlib.sha256(data).hexdigest()
            file_ref = await _blob_upload_file(file_sha, filename, data)

            async with pool.acquire(timeout=10.0) as conn:
                doc_id = await repo.create_document(
                    conn=conn,
                    user_id=current_user.id if current_user else None,
                    input_type=_INPUT_TYPE[file.content_type],
                    language="auto",
                    private_mode=False,
                    mime_type=file.content_type,
                    original_filename=filename,
                    file_storage_ref=file_ref,
                )
                job_id = await repo.create_job(
                    conn=conn, client_id=client_id, document_id=doc_id,
                    doc_length=len(data), urgent=urgent,
                )
            # T-F1.2 / CONTRACT-OTEL: capture the request span's traceparent
            # here so the worker/dispatcher can resume the same trace instead
            # of starting an orphaned root.
            with tracer.start_as_current_span(SPAN_QUEUE_ENQUEUE):
                await enqueue_job(redis_client, job_id, client_id, time.time(), urgent, otel=inject_traceparent())
            record_enqueue()
            jobs.append(JobCreated(
                job_id=str(job_id), document_id=str(doc_id), filename=filename,
                doc_length=len(data), urgent=urgent,
            ))
        except Exception as e:
            logger.warning("Batch upload: skipping %s: %s", filename, e)
            skipped.append(SkippedFile(filename=filename, reason=str(e)))

    # Only error out if EVERY file failed — otherwise it's a partial success.
    if not jobs and skipped:
        raise HTTPException(
            status_code=422,
            detail={"code": "all_failed",
                    "message": "None of the uploaded files could be processed.",
                    "skipped": [s.model_dump() for s in skipped]},
        )

    logger.info("Batch upload: client=%s files=%d jobs=%d skipped=%d urgent=%s",
                client_id, len(files), len(jobs), len(skipped), urgent)
    return BatchUploadResponse(count=len(jobs), jobs=jobs, skipped=skipped)
