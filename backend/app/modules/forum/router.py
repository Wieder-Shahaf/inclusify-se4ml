"""Forum root router (Epic C foundation).

Mounted at /api/v1/forum, wholly gated by FEATURE_FORUM (404 when off).
Feature modules (posts, comments, reactions, dm, notifications) attach their
sub-routers here. The shared media endpoint streams forum media (posts,
comments, DMs) back out of blob storage.
"""
import mimetypes
import re

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core import blob_storage
from app.core.config import settings
from app.modules.forum import comments as comments_module
from app.modules.forum import notifications as notifications_module
from app.modules.forum import posts as posts_module
from app.modules.forum import reactions as reactions_module
from app.modules.forum.deps import current_user, db_pool, require_forum
from app.modules.forum.dm import router as dm_router

router = APIRouter(dependencies=[Depends(require_forum), Depends(current_user)])
router.include_router(posts_module.router)
router.include_router(comments_module.router)
router.include_router(reactions_module.router)  # reactions (T-C1.3)
router.include_router(notifications_module.router)  # notifications (T-C1.5)


_MEDIA_REF_RE = re.compile(
    rf"^blob://{re.escape(settings.AZURE_STORAGE_CONTAINER)}/files/[a-f0-9]{{64}}\.[a-z0-9]{{1,8}}$"
)


# The ref shape (files/{sha256}.{ext} in the default container) is shared with
# ingestion uploads, so shape alone cannot say whether a caller may read a blob:
# it admits other users' source documents too. Authorisation is therefore a
# lookup, not a pattern — the ref must be attached to forum content this caller
# can actually see. Posts and comments are public to signed-in users; a DM
# attachment is readable only by its two participants; anything else (documents,
# reports, another user's upload) matches no row and 404s.
_MEDIA_VISIBLE_SQL = """
SELECT 1 FROM forum_posts WHERE media_ref = $1
UNION ALL
SELECT 1 FROM forum_comments WHERE media_ref = $1
UNION ALL
SELECT 1 FROM direct_messages
 WHERE media_ref = $1
   AND $2::uuid IN (sender_id, recipient_id)
   AND NOT ($2::uuid = ANY(deleted_by))
LIMIT 1
"""


@router.get("/media/{ref:path}")
async def get_media(
    ref: str,
    user: dict = Depends(current_user),
    pool=Depends(db_pool),
):
    """Stream a stored media blob (image/video) the caller is allowed to see."""
    if not _MEDIA_REF_RE.match(ref):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    async with pool.acquire() as conn:
        visible = await conn.fetchval(_MEDIA_VISIBLE_SQL, ref, user["sub"])
    if not visible:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    data = await blob_storage.get(ref)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    content_type = mimetypes.guess_type(ref)[0] or "application/octet-stream"
    return Response(content=data, media_type=content_type)


router.include_router(dm_router)  # dm (T-C1.4)
