"""Forum posts (T-C1.1): create/list/detail feed, joined with author + comment count."""
import hashlib
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status

from app.core import blob_storage
from app.modules.forum.antispam import check_forum_limits
from app.modules.forum.cursor import decode_cursor, page_with_cursor
from app.modules.forum.deps import current_user, db_pool
from app.core.telemetry.forum_metrics import record_forum_action
from app.modules.forum.moderation import moderate_or_raise
from app.modules.forum.schemas import (
    CommentsListResponse, PostDetailResponse, PostOut, PostsListResponse,
)

# Flag+auth gating comes from the parent forum router (include_router forwards its deps).
router = APIRouter()

# COALESCE to a stable display name; shared by posts/comments listing+creation.
AUTHOR_SQL = "COALESCE(u.full_name, split_part(u.email, '@', 1))"


def resolve_media_type(file: Optional[UploadFile], data: Optional[bytes]) -> Optional[str]:
    """Content-type check only — no upload. Returns "image"/"video", or None
    when no file was attached. Raises 400 for anything else.

    Split out of ``store_media`` so callers can reject a bad file BEFORE
    moderation: moderation is fail-closed and waits out a GPU cold start (up
    to MODERATION_TIMEOUT_S), and making someone wait minutes to be told their
    .zip is the wrong type is a papercut. dm.py already validated first; this
    lets posts/comments match it.
    """
    if not data:
        return None
    content_type = file.content_type or "" if file else ""
    if content_type.startswith("image/"):
        return "image"
    if content_type.startswith("video/"):
        return "video"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported media type; only images or videos are allowed",
    )


async def store_media(file: Optional[UploadFile], data: Optional[bytes]) -> tuple[Optional[str], Optional[str]]:
    """Validate + upload optional post/comment media.

    Returns (media_ref, media_type), both None when no file was attached.
    Raises 400 for any content-type that isn't image/* or video/*.
    """
    media_type = resolve_media_type(file, data)
    if media_type is None:
        return None, None
    sha256 = hashlib.sha256(data).hexdigest()
    media_ref = await blob_storage.upload_file_bytes(sha256, file.filename or "upload", data)
    # Storage unconfigured (e.g. no Azurite locally) -> save without media rather than fail the post.
    return (media_ref, media_type) if media_ref else (None, None)


@router.post("/posts", response_model=PostOut, status_code=status.HTTP_201_CREATED)
async def create_post(
    request: Request,
    title: str = Form(..., min_length=1, max_length=200),
    body: str = Form(..., min_length=1, max_length=10000),
    file: Optional[UploadFile] = File(None),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    user_id = user["sub"]
    data = await file.read() if file else None
    await check_forum_limits(request, user_id, "post", media_size=len(data) if data else None)
    resolve_media_type(file, data)  # cheap 400 before the slow, fail-closed moderation call
    await moderate_or_raise(f"{title}\n{body}")
    media_ref, media_type = await store_media(file, data)

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""
            WITH inserted AS (
                INSERT INTO forum_posts (user_id, title, body, media_ref, media_type)
                VALUES ($1, $2, $3, $4, $5)
                RETURNING post_id, user_id, title, body, media_ref, media_type, created_at, updated_at
            )
            SELECT i.*, {AUTHOR_SQL} AS author, 0 AS comment_count
            FROM inserted i JOIN users u ON u.user_id = i.user_id
            """,
            user_id, title, body, media_ref, media_type,
        )
    record_forum_action("post")
    return dict(row)


# Reaction counts + the caller's own reaction, folded into the feed/detail
# queries as scalar subqueries (T-C1.3) — simplest correct form given the
# small forum_reactions table and its (target_type, target_id) index.
REACTION_COLS_SQL = """
                   (SELECT COUNT(*) FROM forum_reactions r WHERE r.target_type = '{t}' AND r.target_id = {col} AND r.reaction = 'like') AS likes,
                   (SELECT COUNT(*) FROM forum_reactions r WHERE r.target_type = '{t}' AND r.target_id = {col} AND r.reaction = 'dislike') AS dislikes,
                   (SELECT r.reaction FROM forum_reactions r WHERE r.target_type = '{t}' AND r.target_id = {col} AND r.user_id = {uid}) AS my_reaction
"""


# Comments per page. Also the cap on the post-detail response, which used to
# return every comment a post had.
COMMENT_PAGE = 50

_COMMENTS_SQL = f"""
    SELECT c.comment_id, c.post_id, c.user_id, c.body, c.media_ref, c.media_type,
           c.created_at, {AUTHOR_SQL} AS author,
           {REACTION_COLS_SQL.format(t="comment", col="c.comment_id", uid="$2")}
    FROM forum_comments c
    JOIN users u ON u.user_id = c.user_id
    WHERE c.post_id = $1
    ORDER BY c.created_at ASC, c.comment_id ASC
    LIMIT $3
"""


@router.get("/posts", response_model=PostsListResponse)
async def list_posts(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1_000_000),
    cursor: Optional[str] = Query(
        None, description="next_cursor from the previous page. Takes precedence over offset."
    ),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Newest-first page of posts.

    Pass `cursor` (echoed from next_cursor) to page; `offset` is kept working
    for older callers but cannot be made safe against concurrent posting — see
    cursor.py. `next_cursor` is null exactly when the last page has been read.

    ORDER BY carries post_id as a tie-break, not just created_at: the seed file
    inserts several posts in one statement, so their timestamps are identical
    and an ordering on created_at alone is not total — the tie group can repeat
    across pages or be skipped entirely.
    """
    where_cursor = ""
    args: list = [limit + 1, offset, user["sub"]]
    if cursor:
        created_at, post_id = decode_cursor(cursor)
        args.extend([created_at, post_id])
        where_cursor = "WHERE (p.created_at, p.post_id) < ($4, $5)"
        offset = 0  # a cursor already names the boundary; skipping past it would drop rows

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT p.post_id, p.user_id, p.title, p.body, p.media_ref, p.media_type,
                   p.created_at, p.updated_at,
                   {AUTHOR_SQL} AS author,
                   (SELECT COUNT(*) FROM forum_comments c WHERE c.post_id = p.post_id) AS comment_count,
                   {REACTION_COLS_SQL.format(t="post", col="p.post_id", uid="$3")}
            FROM forum_posts p
            JOIN users u ON u.user_id = p.user_id
            {where_cursor}
            ORDER BY p.created_at DESC, p.post_id DESC
            LIMIT $1 OFFSET $2
            """,
            *args,
        )

    page, next_cursor = page_with_cursor(rows, limit, "created_at", "post_id")
    return {"posts": [dict(r) for r in page], "next_cursor": next_cursor}


@router.get("/posts/{post_id}", response_model=PostDetailResponse)
async def get_post(post_id: UUID, user: dict = Depends(current_user), pool=Depends(db_pool)):
    user_id = user["sub"]
    async with pool.acquire() as conn:
        post = await conn.fetchrow(
            f"""
            SELECT p.post_id, p.user_id, p.title, p.body, p.media_ref, p.media_type,
                   p.created_at, p.updated_at,
                   {AUTHOR_SQL} AS author,
                   (SELECT COUNT(*) FROM forum_comments c WHERE c.post_id = p.post_id) AS comment_count,
                   {REACTION_COLS_SQL.format(t="post", col="p.post_id", uid="$2")}
            FROM forum_posts p
            JOIN users u ON u.user_id = p.user_id
            WHERE p.post_id = $1
            """,
            post_id, user_id,
        )
        if post is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

        rows = await conn.fetch(_COMMENTS_SQL, post_id, user_id, COMMENT_PAGE + 1)

    page, next_cursor = page_with_cursor(rows, COMMENT_PAGE, "created_at", "comment_id")
    return {
        "post": dict(post),
        "comments": [dict(c) for c in page],
        "comments_next_cursor": next_cursor,
    }


@router.get("/posts/{post_id}/comments", response_model=CommentsListResponse)
async def list_comments(
    post_id: UUID,
    cursor: Optional[str] = Query(None, description="comments_next_cursor from the post detail."),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Comments after `cursor`, oldest-first.

    Comments read forward (ASC), so the cursor is an "after this one" bound —
    the mirror of the newest-first feed. Same tie-break reasoning: comment_id
    makes the ordering total so a burst inserted in one transaction cannot
    straddle a page boundary.
    """
    user_id = user["sub"]
    if cursor:
        created_at, comment_id = decode_cursor(cursor)
        sql = _COMMENTS_SQL.replace(
            "WHERE c.post_id = $1",
            "WHERE c.post_id = $1 AND (c.created_at, c.comment_id) > ($4, $5)",
        )
        args = (post_id, user_id, COMMENT_PAGE + 1, created_at, comment_id)
    else:
        sql, args = _COMMENTS_SQL, (post_id, user_id, COMMENT_PAGE + 1)

    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, *args)

    page, next_cursor = page_with_cursor(rows, COMMENT_PAGE, "created_at", "comment_id")
    return {"comments": [dict(c) for c in page], "next_cursor": next_cursor}
