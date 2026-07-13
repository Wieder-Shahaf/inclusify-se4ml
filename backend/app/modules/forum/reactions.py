"""Forum reactions (T-C1.3, AC-C1): like/dislike on posts and comments.

One reaction per (user, target); ``forum_reactions``' UNIQUE(user_id,
target_type, target_id) constraint gives the endpoint its toggle semantics
for free — set via upsert, clear via delete on a null body.
"""
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.telemetry.forum_metrics import record_forum_action
from app.modules.forum.deps import current_user, db_pool
from app.modules.forum.notifications import notify

router = APIRouter()

_UPSERT_SQL = """
    INSERT INTO forum_reactions (user_id, target_type, target_id, reaction)
    VALUES ($1, $2, $3, $4)
    ON CONFLICT (user_id, target_type, target_id)
    DO UPDATE SET reaction = EXCLUDED.reaction
"""

_DELETE_SQL = "DELETE FROM forum_reactions WHERE user_id = $1 AND target_type = $2 AND target_id = $3"

# my_reaction folded into the same round trip via a second FILTER — one
# query serves both the public counts and the caller's own state.
_COUNTS_SQL = """
    SELECT
        COUNT(*) FILTER (WHERE reaction = 'like') AS likes,
        COUNT(*) FILTER (WHERE reaction = 'dislike') AS dislikes,
        MAX(reaction) FILTER (WHERE user_id = $3) AS my_reaction
    FROM forum_reactions
    WHERE target_type = $1 AND target_id = $2
"""

_MY_STATS_COUNTS_SQL = """
    SELECT
        (SELECT COUNT(*) FROM forum_posts WHERE user_id = $1) AS posts,
        (SELECT COUNT(*) FROM forum_comments WHERE user_id = $1) AS comments
"""

_MY_STATS_REACTIONS_SQL = """
    SELECT
        COUNT(*) FILTER (WHERE reaction = 'like') AS likes_received,
        COUNT(*) FILTER (WHERE reaction = 'dislike') AS dislikes_received
    FROM forum_reactions r
    WHERE (r.target_type = 'post' AND r.target_id IN (SELECT post_id FROM forum_posts WHERE user_id = $1))
       OR (r.target_type = 'comment' AND r.target_id IN (SELECT comment_id FROM forum_comments WHERE user_id = $1))
"""


class ReactionRequest(BaseModel):
    reaction: Optional[Literal["like", "dislike"]] = None


async def _load_target(conn, target_type: str, target_id: UUID):
    """SELECT the post/comment's owner + parent post_id (for the notification
    deep link) — 404 if it doesn't exist."""
    if target_type == "post":
        row = await conn.fetchrow("SELECT user_id, post_id FROM forum_posts WHERE post_id = $1", target_id)
    else:
        row = await conn.fetchrow("SELECT user_id, post_id FROM forum_comments WHERE comment_id = $1", target_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{target_type.capitalize()} not found")
    return row


@router.put("/reactions/{target_type}/{target_id}")
async def set_reaction(
    target_type: Literal["post", "comment"],
    target_id: UUID,
    body: ReactionRequest,
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    user_id = user["sub"]
    async with pool.acquire() as conn:
        target = await _load_target(conn, target_type, target_id)

        if body.reaction is None:
            await conn.execute(_DELETE_SQL, user_id, target_type, target_id)
        else:
            await conn.execute(_UPSERT_SQL, user_id, target_type, target_id, body.reaction)
            record_forum_action("reaction")
            owner_id = str(target["user_id"])
            if owner_id != user_id:
                await notify(conn, owner_id, "reaction", {
                    "reaction": body.reaction,
                    "target_type": target_type,
                    "target_id": str(target_id),
                    "post_id": str(target["post_id"]),
                    "by": user_id,
                })

        counts = await conn.fetchrow(_COUNTS_SQL, target_type, target_id, user_id)

    return {
        "likes": counts["likes"] if counts else 0,
        "dislikes": counts["dislikes"] if counts else 0,
        "my_reaction": counts["my_reaction"] if counts else None,
    }


@router.get("/reactions/my-stats")
async def my_stats(
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    async with pool.acquire() as conn:
        counts = await conn.fetchrow(_MY_STATS_COUNTS_SQL, user["sub"])
        reactions = await conn.fetchrow(_MY_STATS_REACTIONS_SQL, user["sub"])
    return {
        "posts": counts["posts"] if counts else 0,
        "comments": counts["comments"] if counts else 0,
        "likes_received": reactions["likes_received"] if reactions else 0,
        "dislikes_received": reactions["dislikes_received"] if reactions else 0,
    }
