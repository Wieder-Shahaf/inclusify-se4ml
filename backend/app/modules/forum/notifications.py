"""Forum notifications (T-C1.5, AC-C2): persisted + real-time in-app notifications.

``notify()`` is the single write path used by dm.py (new DM) and reactions.py
(like/dislike landing on your own content): insert the row, then push a
best-effort event over the per-user WS channel (CONTRACT-WS). Mirrors dm.py's
"a WS failure never fails the caller" property — and extends it to the insert
itself, so callers can fire-and-forget without wrapping it themselves.
"""
import json
import logging

from fastapi import APIRouter, Depends, Query

from app.modules.admin.router import ws_manager
from app.modules.forum.deps import current_user, db_pool

logger = logging.getLogger(__name__)

router = APIRouter()

_INSERT_SQL = """
    INSERT INTO forum_notifications (user_id, type, payload)
    VALUES ($1, $2, $3::jsonb)
    RETURNING notification_id, type, payload, read_at, created_at
"""

_LIST_SQL = """
    SELECT notification_id, type, payload, read_at, created_at
    FROM forum_notifications
    WHERE user_id = $1
    ORDER BY created_at DESC
    LIMIT $2
"""

_UNREAD_COUNT_SQL = "SELECT COUNT(*) FROM forum_notifications WHERE user_id = $1 AND read_at IS NULL"

_MARK_READ_SQL = "UPDATE forum_notifications SET read_at = NOW() WHERE user_id = $1 AND read_at IS NULL"


def _row_to_notification(row) -> dict:
    d = dict(row)
    payload = d.get("payload")
    # asyncpg has no jsonb codec registered here (see db/repository.py's own
    # json.dumps + ::jsonb pattern) — round-trips as text, parse it back.
    if isinstance(payload, str):
        payload = json.loads(payload)
    created_at = d.get("created_at")
    read_at = d.get("read_at")
    return {
        "notification_id": str(d["notification_id"]),
        "type": d["type"],
        "payload": payload or {},
        "read_at": read_at.isoformat() if read_at else None,
        "created_at": created_at.isoformat() if created_at else None,
    }


async def notify(conn, user_id: str, type_: str, payload: dict) -> None:
    """Persist a notification + best-effort WS push. Never raises."""
    try:
        row = await conn.fetchrow(_INSERT_SQL, user_id, type_, json.dumps(payload))
    except Exception:
        logger.warning("Notification insert failed for %s", user_id, exc_info=True)
        return

    try:
        await ws_manager.send_to_user(
            str(user_id), {"event": "notification", "notification": _row_to_notification(row)}
        )
    except Exception:
        logger.warning("Notification WS delivery to %s failed", user_id, exc_info=True)


@router.get("/notifications")
async def list_notifications(
    limit: int = Query(20, ge=1, le=100),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    async with pool.acquire() as conn:
        rows = await conn.fetch(_LIST_SQL, user["sub"], limit)
        unread_count = await conn.fetchval(_UNREAD_COUNT_SQL, user["sub"])
    return {
        "notifications": [_row_to_notification(r) for r in rows],
        "unread_count": unread_count or 0,
    }


@router.post("/notifications/read")
async def mark_read(
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    async with pool.acquire() as conn:
        await conn.execute(_MARK_READ_SQL, user["sub"])
    return {"ok": True}
