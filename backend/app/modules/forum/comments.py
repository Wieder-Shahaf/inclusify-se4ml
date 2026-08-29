"""Forum comments (T-C1.2): create-only; listing rides the post-detail endpoint."""
from typing import Optional
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status

from app.modules.forum.antispam import check_forum_limits
from app.modules.forum.deps import current_user, db_pool
from app.core.telemetry.forum_metrics import record_forum_action
from app.modules.forum.moderation import moderate_or_raise
from app.modules.forum.posts import AUTHOR_SQL, resolve_media_type, store_media
from app.modules.forum.schemas import CommentOut

# Flag+auth gating comes from the parent forum router (include_router forwards its deps).
router = APIRouter()


@router.post("/posts/{post_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
async def create_comment(
    post_id: UUID,
    request: Request,
    body: str = Form(..., min_length=1, max_length=5000),
    file: Optional[UploadFile] = File(None),
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    user_id = user["sub"]
    data = await file.read() if file else None

    # The existence check gets its own short connection, which is RELEASED
    # before moderation runs. moderate_or_raise() waits on the shared model
    # semaphore and then on the model itself; holding a pool connection across
    # that starved the pool (max_size=10) for every other request in the
    # process -- measured at 3.78s for an unrelated GET while 12 comments were
    # in flight, against 0.04s for create_post, which already moderates
    # outside its acquire. See app/modules/forum/posts.py.
    async with pool.acquire() as conn:
        exists = await conn.fetchval("SELECT 1 FROM forum_posts WHERE post_id = $1", post_id)
    if not exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    await check_forum_limits(request, user_id, "comment", media_size=len(data) if data else None)
    resolve_media_type(file, data)  # cheap 400 before the slow, fail-closed moderation call
    await moderate_or_raise(body)
    media_ref, media_type = await store_media(file, data)

    async with pool.acquire() as conn:
        try:
            row = await conn.fetchrow(
                f"""
                WITH inserted AS (
                    INSERT INTO forum_comments (post_id, user_id, body, media_ref, media_type)
                    VALUES ($1, $2, $3, $4, $5)
                    RETURNING comment_id, post_id, user_id, body, media_ref, media_type, created_at
                )
                SELECT i.*, {AUTHOR_SQL} AS author
                FROM inserted i JOIN users u ON u.user_id = i.user_id
                """,
                post_id, user_id, body, media_ref, media_type,
            )
        except asyncpg.ForeignKeyViolationError:
            # The post was removed between the check above and this insert.
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    record_forum_action("comment")
    return dict(row)
