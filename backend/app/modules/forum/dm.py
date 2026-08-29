"""Direct messages (T-C1.4, AC-C2): 1:1 private chat, real-time + persisted.

RBAC is structural — every query below is scoped to the caller's own id
(``payload["sub"]``), so a third party can never read someone else's thread.
Sends run through the shared moderation/antispam seams before persisting,
then push a best-effort event over the per-user WS channel (CONTRACT-WS) —
a WS failure never fails the HTTP request, the message is already durable.
"""
import hashlib
import logging
import uuid
from typing import Optional

import asyncpg

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status

from app.core import blob_storage
from app.modules.admin.router import ws_manager
from app.modules.forum.antispam import check_forum_limits
from app.modules.forum.cursor import decode_cursor, page_with_cursor
from app.modules.forum.deps import current_user, db_pool
from app.core.telemetry.forum_metrics import record_forum_action
from app.modules.forum.moderation import moderate_or_raise
from app.modules.forum.notifications import notify

logger = logging.getLogger(__name__)

router = APIRouter()

_ALLOWED_MEDIA_PREFIXES = ("image/", "video/")

_INSERT_DM_SQL = """
    WITH ins AS (
        INSERT INTO direct_messages (sender_id, recipient_id, body, media_ref, media_type)
        VALUES ($1, $2, $3, $4, $5)
        RETURNING message_id, sender_id, recipient_id, body, media_ref, media_type, created_at, read_at
    )
    SELECT ins.*, COALESCE(u.full_name, split_part(u.email, '@', 1)) AS sender_name
    FROM ins JOIN users u ON u.user_id = ins.sender_id
"""

# message_id tie-breaks created_at so the ordering is total: two messages can
# share a timestamp, and a non-unique sort key has no stable "next" — the tie
# group can repeat across pages or be skipped. Same reasoning as the feed.
_THREAD_SQL = """
    SELECT message_id, sender_id, recipient_id, body, media_ref, media_type, created_at, read_at
    FROM direct_messages
    WHERE ((sender_id = $1 AND recipient_id = $2) OR (sender_id = $2 AND recipient_id = $1))
      AND NOT ($1 = ANY(deleted_by))
    ORDER BY created_at DESC, message_id DESC
    LIMIT $3 OFFSET $4
"""

# Paging backwards into history: strictly older than the oldest message held.
_THREAD_BEFORE_SQL = """
    SELECT message_id, sender_id, recipient_id, body, media_ref, media_type, created_at, read_at
    FROM direct_messages
    WHERE ((sender_id = $1 AND recipient_id = $2) OR (sender_id = $2 AND recipient_id = $1))
      AND NOT ($1 = ANY(deleted_by))
      AND (created_at, message_id) < ($4, $5)
    ORDER BY created_at DESC, message_id DESC
    LIMIT $3
"""

# Latest message per counterpart: window down to one row/counterpart, then
# order the collapsed set by recency for the conversation list.
_CONVERSATIONS_SQL = """
    SELECT t.counterpart_id, u.full_name, u.email,
           t.body, t.media_type, t.created_at, t.sender_id,
           (SELECT COUNT(*) FROM direct_messages dm2
            WHERE dm2.recipient_id = $1 AND dm2.sender_id = t.counterpart_id
              AND dm2.read_at IS NULL
              AND NOT ($1 = ANY(dm2.deleted_by))) AS unread_count,
           -- Has the counterpart read anything the caller sent? Gates the
           -- "delete for everyone" option in the UI (see delete_conversation).
           EXISTS (SELECT 1 FROM direct_messages dm3
                   WHERE dm3.sender_id = $1 AND dm3.recipient_id = t.counterpart_id
                     AND dm3.read_at IS NOT NULL) AS other_seen
    FROM (
        SELECT DISTINCT ON (counterpart_id)
            counterpart_id, body, media_type, created_at, sender_id
        FROM (
            SELECT
                CASE WHEN sender_id = $1 THEN recipient_id ELSE sender_id END AS counterpart_id,
                body, media_type, created_at, sender_id
            FROM direct_messages
            WHERE (sender_id = $1 OR recipient_id = $1)
              AND NOT ($1 = ANY(deleted_by))
        ) x
        ORDER BY counterpart_id, created_at DESC
    ) t
    JOIN users u ON u.user_id = t.counterpart_id
    ORDER BY t.created_at DESC
    LIMIT $2
"""

_SEARCH_USERS_SQL = """
    SELECT user_id, email, full_name
    FROM users
    WHERE user_id != $1
      AND ($2 = '' OR email ILIKE $2 OR full_name ILIKE $2)
    ORDER BY email
    LIMIT 10
"""


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _display_name(full_name: Optional[str], email: str) -> str:
    return full_name or email.split("@")[0]


def _row_to_message(row) -> dict:
    d = dict(row)
    created_at = d.get("created_at")
    read_at = d.get("read_at")
    return {
        "message_id": str(d["message_id"]),
        "sender_id": str(d["sender_id"]),
        "recipient_id": str(d["recipient_id"]),
        "sender_name": d.get("sender_name"),
        "body": d["body"],
        "media_ref": d["media_ref"],
        "media_type": d["media_type"],
        "created_at": created_at.isoformat() if created_at else None,
        "read_at": read_at.isoformat() if read_at else None,
        # Tick state for the sender's own bubbles: 'read' once the recipient
        # opened the thread, else 'sent' (no separate delivery ack is tracked).
        "status": "read" if read_at else "sent",
    }


def _row_to_conversation(row) -> dict:
    d = dict(row)
    created_at = d.get("created_at")
    return {
        "counterpart_id": str(d["counterpart_id"]),
        "counterpart_name": _display_name(d.get("full_name"), d["email"]),
        "last_message": d["body"],
        "last_media_type": d["media_type"],
        "last_sender_id": str(d["sender_id"]),
        "created_at": created_at.isoformat() if created_at else None,
        "unread_count": int(d.get("unread_count") or 0),
        "other_seen": bool(d.get("other_seen")),
    }


def _row_to_user(row) -> dict:
    d = dict(row)
    return {
        "user_id": str(d["user_id"]),
        "email": d["email"],
        "display_name": _display_name(d.get("full_name"), d["email"]),
    }


@router.post("/dm/{recipient_user_id}", status_code=status.HTTP_201_CREATED)
async def send_dm(
    recipient_user_id: str,
    request: Request,
    body: str = Form(..., min_length=1, max_length=5000),
    file: Optional[UploadFile] = File(None),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Send a DM: 404/self/limits/moderation, then persist + push over WS."""
    sender_id = user["sub"]
    if recipient_user_id == sender_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot message yourself")
    if not _is_uuid(recipient_user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipient not found")

    media_type = None
    data = None
    if file is not None:
        if not (file.content_type or "").startswith(_ALLOWED_MEDIA_PREFIXES):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only image or video attachments are allowed",
            )
        media_type = "image" if file.content_type.startswith("image/") else "video"
        data = await file.read()

    # The recipient lookup gets its own short connection, RELEASED before
    # moderation. moderate_or_raise() waits on the shared model semaphore and
    # then the model; holding a pool connection (max_size=10) across that
    # stalled every other request -- 3.77s for an unrelated GET with 12 DMs in
    # flight, against 0.04s for create_post, which moderates outside its
    # acquire. See app/modules/forum/posts.py.
    async with pool.acquire() as conn:
        recipient = await conn.fetchrow("SELECT user_id FROM users WHERE user_id = $1", recipient_user_id)
    if recipient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipient not found")

    await check_forum_limits(request, sender_id, scope="dm", media_size=len(data) if data is not None else None)
    await moderate_or_raise(body)

    media_ref = None
    if data is not None:
        sha256 = hashlib.sha256(data).hexdigest()
        media_ref = await blob_storage.upload_file_bytes(sha256, file.filename or "upload.bin", data)

    async with pool.acquire() as conn:
        try:
            row = await conn.fetchrow(_INSERT_DM_SQL, sender_id, recipient_user_id, body, media_ref, media_type)
        except asyncpg.ForeignKeyViolationError:
            # The recipient was deleted between the lookup above and this insert.
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipient not found")

    record_forum_action("dm")
    message = _row_to_message(row)

    try:
        await ws_manager.send_to_user(recipient_user_id, {"event": "dm", "message": message})
    except Exception:
        # ponytail: delivery is best-effort — the message is already persisted,
        # the recipient picks it up on next history load / reconnect.
        logger.warning("DM WS delivery to %s failed", recipient_user_id, exc_info=True)

    # Persisted + real-time notification (T-C1.5) — best-effort like the WS
    # push above: the message is already durable, so even a failure to
    # acquire a conn here must not fail the send.
    try:
        async with pool.acquire() as conn:
            await notify(conn, recipient_user_id, "dm", {
                "from": row["sender_name"],
                "from_id": sender_id,
                "preview": body[:80],
            })
    except Exception:
        logger.warning("DM notification for %s failed", recipient_user_id, exc_info=True)

    return message


# One row per counterpart, so this is bounded by the number of people the
# caller has ever messaged — not by message volume. It is capped anyway because
# the query does an unread-count and a read-receipt lookup PER ROW, so an
# unbounded result is unbounded work. No cursor: at this ceiling the list is
# complete for anything this app will see, and paging a sidebar that already
# scrolls would add a control nobody needs.
CONVERSATIONS_CAP = 500


@router.get("/dm/conversations")
async def list_conversations(
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """The caller's conversation list — latest message per counterpart."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(_CONVERSATIONS_SQL, user["sub"], CONVERSATIONS_CAP)
    conversations = [_row_to_conversation(r) for r in rows]
    for c in conversations:
        c["online"] = ws_manager.is_online(c["counterpart_id"])
    return {"conversations": conversations}


@router.get("/dm/users")
async def search_users(
    q: str = Query(""),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Minimal user directory to start a chat — name/email prefix search."""
    pattern = f"{q.strip()}%" if q.strip() else ""
    async with pool.acquire() as conn:
        rows = await conn.fetch(_SEARCH_USERS_SQL, user["sub"], pattern)
    return {"users": [_row_to_user(r) for r in rows]}


@router.get("/dm/{other_user_id}")
async def get_thread(
    other_user_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1_000_000),
    cursor: Optional[str] = Query(
        None, description="next_cursor from a previous page — returns OLDER messages."
    ),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """The two-party thread, oldest→newest within the page (RBAC: caller-scoped).

    The newest messages come first without a cursor, which is the end of the
    conversation a reader wants. `cursor` then walks backwards into history;
    `next_cursor` is null once the thread has been read to its start. `offset`
    still works for older callers, but it slides under concurrent sending — a
    message that arrives mid-read shifts every older row by one.
    """
    if not _is_uuid(other_user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    caller = user["sub"]
    async with pool.acquire() as conn:
        if cursor:
            created_at, message_id = decode_cursor(cursor)
            rows = await conn.fetch(
                _THREAD_BEFORE_SQL, caller, other_user_id, limit + 1, created_at, message_id
            )
        else:
            rows = await conn.fetch(
                _THREAD_SQL, caller, other_user_id, limit + 1, offset
            )

    page, next_cursor = page_with_cursor(list(rows), limit, "created_at", "message_id")
    return {
        "messages": [_row_to_message(r) for r in reversed(page)],
        "limit": limit,
        "offset": offset,
        "next_cursor": next_cursor,
        "other_online": ws_manager.is_online(other_user_id),
    }


@router.post("/dm/{other_user_id}/read")
async def mark_thread_read(
    other_user_id: str,
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Mark all inbound messages from `other_user_id` as read (recipient opened
    the thread). Best-effort WS push flips the sender's ticks to 'read' live."""
    if not _is_uuid(other_user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    reader_id = user["sub"]
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE direct_messages SET read_at = NOW() "
            "WHERE recipient_id = $1 AND sender_id = $2 AND read_at IS NULL",
            reader_id, other_user_id,
        )
    read_count = int(result.split()[-1]) if result.startswith("UPDATE") else 0
    if read_count:
        try:
            await ws_manager.send_to_user(other_user_id, {"event": "dm_read", "reader_id": reader_id})
        except Exception:
            logger.warning("DM read-receipt WS push to %s failed", other_user_id, exc_info=True)
    return {"ok": True, "read_count": read_count}


@router.delete("/dm/{other_user_id}/conversation", status_code=status.HTTP_200_OK)
async def delete_conversation(
    other_user_id: str,
    scope: str = Query("me", pattern="^(me|both)$"),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Delete a conversation.

    ``scope=me`` (default) hides the thread from the caller only — a soft delete
    that appends the caller to ``deleted_by`` so the other party keeps their copy.

    ``scope=both`` hard-deletes the thread for everyone, but is refused (409) once
    the counterpart has read any message the caller sent. The read check is
    enforced here — the UI flag (``other_seen``) is a hint, not the boundary.
    """
    if not _is_uuid(other_user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    caller_id = user["sub"]

    async with pool.acquire() as conn:
        if scope == "both":
            seen = await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM direct_messages "
                "WHERE sender_id = $1 AND recipient_id = $2 AND read_at IS NOT NULL)",
                caller_id, other_user_id,
            )
            if seen:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot delete for everyone — the other person has already seen your messages.",
                )
            result = await conn.execute(
                "DELETE FROM direct_messages "
                "WHERE (sender_id = $1 AND recipient_id = $2) "
                "   OR (sender_id = $2 AND recipient_id = $1)",
                caller_id, other_user_id,
            )
            deleted = int(result.split()[-1]) if result.startswith("DELETE") else 0
        else:
            # Soft delete: append caller to deleted_by where not already present.
            result = await conn.execute(
                "UPDATE direct_messages "
                "SET deleted_by = array_append(deleted_by, $1::uuid) "
                "WHERE ((sender_id = $1 AND recipient_id = $2) "
                "    OR (sender_id = $2 AND recipient_id = $1)) "
                "  AND NOT ($1 = ANY(deleted_by))",
                caller_id, other_user_id,
            )
            deleted = int(result.split()[-1]) if result.startswith("UPDATE") else 0

    # Only a hard delete affects the counterpart — nudge their client to refresh.
    if scope == "both" and deleted:
        try:
            await ws_manager.send_to_user(other_user_id, {"event": "dm_deleted", "other_user_id": caller_id})
        except Exception:
            logger.warning("DM delete WS push to %s failed", other_user_id, exc_info=True)

    return {"ok": True, "deleted": deleted, "scope": scope}

