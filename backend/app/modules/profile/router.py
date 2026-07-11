import hashlib
import re
import uuid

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


def _pool(request: Request):
    if not getattr(request.app.state, "db_pool", None):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not available")
    return request.app.state.db_pool


@router.get("/me/history/{run_id}")
async def get_analysis_detail(
    run_id: uuid.UUID,
    request: Request,
    user: dict = Depends(get_current_user_from_token),
):
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        detail = await repo.get_run_details(conn, run_id, user_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")
    return {
        "run_id": str(detail["run_id"]),
        "document_id": str(detail["document_id"]),
        "title": detail["title"],
        "filename": detail["original_filename"],
        "input_type": detail["input_type"],
        "language": detail["detected_language"] or detail["language"],
        "page_count": detail["page_count"],
        "analyzed_at": detail["started_at"].isoformat() if detail["started_at"] else None,
        "runtime_ms": detail["runtime_ms"],
        "status": detail["status"],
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
    pool = _pool(request)
    user_id = uuid.UUID(user["sub"])
    async with pool.acquire() as conn:
        deleted = await repo.soft_delete_run(conn, run_id, user_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")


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
    offset: int = Query(default=0, ge=0),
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
            "analyzed_at": a["started_at"].isoformat() if a["started_at"] else None,
            "runtime_ms": a["runtime_ms"],
            "findings_count": int(a["findings_count"]),
            "findings_low": int(a["findings_low"]),
            "findings_medium": int(a["findings_medium"]),
            "findings_high": int(a["findings_high"]),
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
