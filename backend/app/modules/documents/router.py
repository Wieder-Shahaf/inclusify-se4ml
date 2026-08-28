"""Personal area router — per-user document listing (T-A2.2, FR-A3/AC-A2).

No feature flag: this is core Epic A product, not a P2-gated feature.
"""
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.auth.users import current_active_user
from app.core import blob_storage
from app.core.deps import require_feature
from app.db import repository as repo
from app.db.models import User
from app.modules.queue.scheduling_index import client_queue_key, enqueue_job

from . import queries

router = APIRouter()


def _pool(request: Request):
    if not getattr(request.app.state, "db_pool", None):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not available")
    return request.app.state.db_pool


def _utc_iso(dt: Optional[datetime]) -> Optional[str]:
    # DB timestamps are naive UTC (TIMESTAMP columns) — tag them as UTC so
    # browsers don't parse the ISO string as local time (same as profile router).
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt else None


def _serialize_report(r: dict) -> dict:
    return {
        "run_id": str(r["run_id"]),
        "status": r["status"],
        "started_at": _utc_iso(r["started_at"]),
        "finished_at": _utc_iso(r["finished_at"]),
        "findings_count": int(r["findings_count"]),
    }


@router.get("")
async def list_my_documents(
    request: Request,
    user: User = Depends(current_active_user),
):
    """The caller's own documents with their reports and status (AC-A2, AC-B4).

    Ownership is enforced server-side from the authenticated user's id (never
    a client-supplied id) — this route takes no id parameter at all, so
    there is no input through which another user's documents could be
    requested.

    The per-document `status` is re-sourced from analysis_jobs.status
    (T-B1.2) when a job exists for the document — this reflects the queue's
    queued|running|done|failed lifecycle live, before any analysis_runs row
    exists. Documents uploaded via the baseline single-doc path (no job row,
    e.g. via /analyze) keep falling back to the latest analysis_runs.status,
    exactly as before T-B1.2. Response shape is unchanged either way.
    """
    pool = _pool(request)
    async with pool.acquire() as conn:
        docs = await queries.get_user_documents(conn, user.id)

    return {
        "documents": [
            {
                "document_id": str(d["document_id"]),
                "title": d["title"],
                "filename": d["original_filename"],
                "input_type": d["input_type"],
                "language": d["detected_language"] or d["language"],
                "page_count": d["page_count"],
                "created_at": _utc_iso(d["created_at"]),
                "status": d["job_status"] or (d["reports"][0]["status"] if d["reports"] else None),
                # Why the latest job failed (e.g. "Document exceeds 50 page
                # limit") — surfaced in My Analyses so users don't need logs.
                "error": d["job_error"],
                "reports": [_serialize_report(r) for r in d["reports"]],
            }
            for d in docs
        ],
        "total": len(docs),
    }


@router.post("/{document_id}/reanalyze", dependencies=[Depends(require_feature("queue"))])
async def reanalyze_document(
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_active_user),
):
    """Re-queue a document for analysis (merged My Analyses "Re-analyze" action).

    Reuses the already-stored extracted text — no re-upload/re-extraction. Creates
    a fresh queued analysis_jobs row (client_id = owner id for fair-share) and
    enqueues it, mirroring the batch intake path.
    """
    pool = _pool(request)
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)
    async with pool.acquire() as conn:
        doc = await repo.get_document(conn, document_id)
        if doc is None or doc["user_id"] != user.id or doc["deleted_at"] is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        text_ref = doc["text_storage_ref"]
        file_ref = doc["file_storage_ref"]
        if not text_ref and not file_ref:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot re-analyze: the original document is no longer stored.")
        # doc_length feeds SJF; use the stored text length when available, else 0
        # (a fast-intake doc's text is re-extracted from file_ref by the worker).
        doc_length = 0
        if text_ref:
            text = await blob_storage.download_text(text_ref)
            if text:
                doc_length = len(text)
            elif not file_ref:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot re-analyze: stored text unavailable.")
        # One active job per document. The pre-check gives a clear 409 for the
        # ordinary "clicked it twice" case; the unique index (migration 014) is
        # what actually holds when the clicks arrive together -- four truly
        # concurrent requests each returned 200 before it existed, leaving the
        # document with five runs off one user action.
        if await repo.get_active_job_for_document(conn, document_id) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This document is already queued or being analyzed.",
            )
        client_id = str(user.id)
        try:
            job_id = await repo.create_job(
                conn=conn, client_id=client_id, document_id=document_id,
                doc_length=doc_length, urgent=False,
            )
        except asyncpg.UniqueViolationError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This document is already queued or being analyzed.",
            )
    await enqueue_job(redis_client, job_id, client_id, time.time(), urgent=False)
    return {"job_id": str(job_id), "document_id": str(document_id), "status": "queued"}


@router.post("/{document_id}/cancel", dependencies=[Depends(require_feature("queue"))])
async def cancel_document(
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_active_user),
):
    """Cancel a document's active (queued/running) job (merged My Analyses "Cancel").

    Marks the job cancelled and removes it from the Redis scheduling index so the
    dispatcher never picks it up; an already-dispatched job bails at the worker's
    terminal-status guard.
    """
    pool = _pool(request)
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)
    async with pool.acquire() as conn:
        doc = await repo.get_document(conn, document_id)
        if doc is None or doc["user_id"] != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        job = await repo.get_active_job_for_document(conn, document_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No active job to cancel.")
        await repo.set_job_status(conn, job["job_id"], "cancelled", error_message="cancelled by user")
        client_id = job["client_id"]
    if redis_client is not None:
        try:
            await redis_client.zrem(client_queue_key(client_id), str(job["job_id"]))
        except Exception:
            pass
    return {"document_id": str(document_id), "job_id": str(job["job_id"]), "status": "cancelled"}


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_active_user),
):
    """Hard-delete one of the caller's documents NOW — DB rows (cascade:
    jobs/runs/findings) + its orphaned blobs. Used for cancelled docs the 24h
    purge cron hasn't reclaimed yet: deleting immediately leaves the cron nothing
    to do for this file. Also drops any still-active job from the Redis scheduling
    index so the dispatcher never picks it up.
    """
    pool = _pool(request)
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)
    async with pool.acquire() as conn:
        doc = await repo.get_document(conn, document_id)
        if doc is None or doc["user_id"] != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        job = await repo.get_active_job_for_document(conn, document_id)
        orphan_refs = await repo.delete_document(conn, document_id)
    if job is not None and redis_client is not None:
        try:
            await redis_client.zrem(client_queue_key(job["client_id"]), str(job["job_id"]))
        except Exception:
            pass
    for ref in orphan_refs:
        await blob_storage.delete(ref)
    return None
