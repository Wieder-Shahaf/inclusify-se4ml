"""Personal area router — per-user document listing (T-A2.2, FR-A3/AC-A2).

No feature flag: this is core Epic A product, not a P2-gated feature.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.auth.users import current_active_user
from app.db.models import User

from . import queries

router = APIRouter()


def _pool(request: Request):
    if not getattr(request.app.state, "db_pool", None):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not available")
    return request.app.state.db_pool


def _serialize_report(r: dict) -> dict:
    return {
        "run_id": str(r["run_id"]),
        "status": r["status"],
        "started_at": r["started_at"].isoformat() if r["started_at"] else None,
        "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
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
                "created_at": d["created_at"].isoformat() if d["created_at"] else None,
                "status": d["job_status"] or (d["reports"][0]["status"] if d["reports"] else None),
                "reports": [_serialize_report(r) for r in d["reports"]],
            }
            for d in docs
        ],
        "total": len(docs),
    }
