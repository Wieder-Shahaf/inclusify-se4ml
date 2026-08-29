import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response

from app.auth.deps import get_current_user_from_token
from app.core import blob_storage
from app.core.config import settings
from app.db import repository as repo
from .schemas import ProfileRead, ProfileUpdate


router = APIRouter()

# Avatars live under a dedicated blob prefix so the public serve route can be
# pinned to it — a generic ref-based serve would leak stored document text.
_AVATAR_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
_AVATAR_NAME_RE = re.compile(r"^[a-f0-9]{64}\.(png|jpg|gif|webp)$")
_MAX_AVATAR_BYTES = 5 * 1024 * 1024


def _utc_iso(dt: Optional[datetime]) -> Optional[str]:
    # DB timestamps are naive UTC (TIMESTAMP columns) — tag them as UTC so
    # browsers don't parse the ISO string as local time.
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt else None


def _pool(request: Request):
    if not getattr(request.app.state, "db_pool", None):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not available")
    return request.app.state.db_pool


@router.get("/me/history/{run_id}")
async def get_analysis_detail(
    run_id: uuid.UUID,
    request: Request,
    include_text: bool = Query(default=False),
    user: dict = Depends(get_current_user_from_token),
):
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        detail = await repo.get_run_details(conn, run_id, user_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")
    # Opt-in only (report regeneration needs it) — the detail modal doesn't,
    # and shipping the full document text on every open would be waste.
    text = None
    if include_text and detail.get("text_storage_ref"):
        text = await blob_storage.download_text(detail["text_storage_ref"])
    return {
        "text": text,
        "run_id": str(detail["run_id"]),
        "document_id": str(detail["document_id"]),
        "title": detail["title"],
        "filename": detail["original_filename"],
        "input_type": detail["input_type"],
        "language": detail["detected_language"] or detail["language"],
        "page_count": detail["page_count"],
        "analyzed_at": _utc_iso(detail["started_at"]),
        "runtime_ms": detail["runtime_ms"],
        "status": detail["status"],
        "score": float(detail["score"]) if detail["score"] is not None else None,
        "findings": [
            {
                "finding_id": str(f["finding_id"]),
                "category": f["category"],
                "severity": f["severity"],
                "start_idx": f["start_idx"],
                "end_idx": f["end_idx"],
                "confidence": f["confidence"],
                "explanation": f["explanation"],
                "excerpt": f["excerpt_redacted"],
                # The caller's own 'up'/'down' vote on this finding, or None.
                "my_vote": f["my_vote"],
                "suggestion": f["replacement_text"],
                "citation": (
                    {"name": f["source_name"], "url": f["source_url"]}
                    if f["source_name"] else None
                ),
            }
            for f in detail["findings"]
        ],
    }


@router.delete("/me/history/{run_id}", status_code=204)
async def delete_analysis(
    run_id: uuid.UUID,
    request: Request,
    user: dict = Depends(get_current_user_from_token),
):
    """Delete the document this run belongs to, and with it all of its runs.

    The run_id is an address, not the unit of deletion: the history page shows
    one row per document (frontend/app/[locale]/history/page.tsx) and identifies
    each row by one of its run ids, so removing that row means removing the
    document. A re-analysed document therefore loses every one of its runs here,
    which is intended -- see repo.soft_delete_document_by_run.
    """
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        deleted = await repo.soft_delete_document_by_run(conn, run_id, user_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")


# Generated report PDFs live in blob storage at reports/{run_id}.pdf — the key
# is derived from the run_id, so no DB column is needed to track them.
_MAX_REPORT_BYTES = 10 * 1024 * 1024  # generated reports are well under 1 MB


async def _require_owned_run(request: Request, run_id: uuid.UUID, user: dict) -> None:
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        owned = await repo.run_owned_by_user(conn, run_id, user_id)
    if not owned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")


@router.put("/me/history/{run_id}/report", status_code=204)
async def upload_analysis_report(
    run_id: uuid.UUID,
    request: Request,
    user: dict = Depends(get_current_user_from_token),
):
    """Store the client-generated report PDF so it can be re-downloaded later."""
    await _require_owned_run(request, run_id, user)

    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > _MAX_REPORT_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Report too large")
    body = await request.body()
    if len(body) > _MAX_REPORT_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Report too large")
    if not body.startswith(b"%PDF"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body must be a PDF")

    stored = await blob_storage.upload_report(str(run_id), body)
    if stored is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Storage unavailable")


@router.get("/me/history/{run_id}/report")
async def download_analysis_report(
    run_id: uuid.UUID,
    request: Request,
    user: dict = Depends(get_current_user_from_token),
):
    await _require_owned_run(request, run_id, user)

    data = await blob_storage.download_report(str(run_id))
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not available")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="inclusify_report_{run_id}.pdf"'},
    )


@router.get("/me/profile", response_model=ProfileRead)
async def get_profile(
    request: Request,
    user: dict = Depends(get_current_user_from_token),
):
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT full_name, profession, institution, photo_url FROM users WHERE user_id = $1",
            user_id,
        )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return dict(row)


@router.patch("/me/profile", response_model=ProfileRead)
async def update_profile(
    body: ProfileUpdate,
    request: Request,
    user: dict = Depends(get_current_user_from_token),
):
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    updates = body.model_dump(exclude_none=True)
    if not updates:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT full_name, profession, institution, photo_url FROM users WHERE user_id = $1",
                user_id,
            )
        return dict(row) if row else {}

    set_clauses = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(updates.keys()))
    values = list(updates.values())
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"UPDATE users SET {set_clauses}, updated_at = NOW() WHERE user_id = $1 "
            f"RETURNING full_name, profession, institution, photo_url",
            user_id,
            *values,
        )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return dict(row)


@router.post("/me/avatar", response_model=ProfileRead)
async def upload_avatar(
    request: Request,
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user_from_token),
):
    """Store a profile photo and set users.photo_url to its serve path.

    The image goes to a dedicated `avatars/` blob prefix; photo_url is a
    relative API path the frontend prefixes with NEXT_PUBLIC_API_URL.
    """
    if file.content_type not in _AVATAR_EXT:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Avatar must be a PNG, JPEG, GIF or WebP image.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file.")
    if len(data) > _MAX_AVATAR_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Avatar too large (5MB limit).")

    sha = hashlib.sha256(data).hexdigest()
    ext = _AVATAR_EXT[file.content_type]
    ref = await blob_storage.put(f"avatars/{sha}.{ext}", data, overwrite=True)
    if ref is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Avatar storage unavailable.")

    photo_url = f"/api/v1/users/avatar/{sha}.{ext}"
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        ok = await repo.set_user_photo(conn, user_id, photo_url)
        if not ok:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        row = await conn.fetchrow(
            "SELECT full_name, profession, institution, photo_url FROM users WHERE user_id = $1",
            user_id,
        )
    return dict(row)


@router.get("/avatar/{filename}")
async def serve_avatar(filename: str):
    """Public avatar serve, pinned to the avatars/ prefix + sha filename pattern
    so no other blob (e.g. document text) can be requested through it."""
    if not _AVATAR_NAME_RE.match(filename):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    ref = f"blob://{settings.AZURE_STORAGE_CONTAINER}/avatars/{filename}"
    data = await blob_storage.get(ref)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    ext = filename.rsplit(".", 1)[1]
    media_type = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}[ext]
    return Response(content=data, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@router.get("/me/history")
async def get_history(
    request: Request,
    user: dict = Depends(get_current_user_from_token),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=1_000_000),
):
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        analyses = await repo.get_user_history(conn, user_id, limit=limit, offset=offset)
        kpis_raw = await repo.get_user_history_kpis(conn, user_id)

    total = int(kpis_raw["total_analyses"])
    total_findings = int(kpis_raw["total_findings"])

    serialized = []
    for a in analyses:
        serialized.append({
            "run_id": str(a["run_id"]),
            "document_id": str(a["document_id"]),
            "title": a["title"],
            "filename": a["original_filename"],
            "input_type": a["input_type"],
            "language": a["detected_language"] or a["language"],
            "page_count": a["page_count"],
            "analyzed_at": _utc_iso(a["started_at"]),
            "runtime_ms": a["runtime_ms"],
            "findings_count": int(a["findings_count"]),
            "findings_low": int(a["findings_low"]),
            "findings_medium": int(a["findings_medium"]),
            "findings_high": int(a["findings_high"]),
            "score": float(a["score"]) if a["score"] is not None else None,
        })

    return {
        "kpis": {
            "total_analyses": total,
            "total_findings": total_findings,
            "avg_issues_per_doc": round(total_findings / total, 1) if total > 0 else 0.0,
            "findings_low": int(kpis_raw["findings_low"]),
            "findings_medium": int(kpis_raw["findings_medium"]),
            "findings_high": int(kpis_raw["findings_high"]),
        },
        "analyses": serialized,
        "total": total,
        "limit": limit,
        "offset": offset,
    }
