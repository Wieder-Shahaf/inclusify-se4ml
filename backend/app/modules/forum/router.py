"""Forum root router (Epic C foundation).

Mounted at /api/v1/forum, wholly gated by FEATURE_FORUM (404 when off).
Feature modules (posts, comments, reactions, dm, notifications) attach their
sub-routers here. The shared media endpoint streams forum media (posts,
comments, DMs) back out of blob storage.
"""
import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core import blob_storage
from app.modules.forum import comments as comments_module
from app.modules.forum import notifications as notifications_module
from app.modules.forum import posts as posts_module
from app.modules.forum import reactions as reactions_module
from app.modules.forum.deps import current_user, require_forum
from app.modules.forum.dm import router as dm_router

router = APIRouter(dependencies=[Depends(require_forum), Depends(current_user)])
router.include_router(posts_module.router)
router.include_router(comments_module.router)
router.include_router(reactions_module.router)  # reactions (T-C1.3)
router.include_router(notifications_module.router)  # notifications (T-C1.5)


# ponytail: auth-required + unguessable sha256-based refs guards DM media;
# per-conversation ACL on media only if the course demo ever needs it.
@router.get("/media/{ref:path}")
async def get_media(ref: str):
    """Stream a stored media blob (image/video) by its storage ref."""
    data = await blob_storage.get(ref)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    content_type = mimetypes.guess_type(ref)[0] or "application/octet-stream"
    return Response(content=data, media_type=content_type)


router.include_router(dm_router)  # dm (T-C1.4)
