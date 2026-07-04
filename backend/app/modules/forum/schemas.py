"""Pydantic response schemas for forum posts/comments (T-C1.1, T-C1.2)."""
from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class PostOut(BaseModel):
    post_id: UUID
    user_id: UUID
    author: str
    title: str
    body: str
    media_ref: Optional[str] = None
    media_type: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    comment_count: int = 0
    likes: int = 0
    dislikes: int = 0
    my_reaction: Optional[str] = None


class PostsListResponse(BaseModel):
    posts: list[PostOut]


class CommentOut(BaseModel):
    comment_id: UUID
    post_id: UUID
    user_id: UUID
    author: str
    body: str
    media_ref: Optional[str] = None
    media_type: Optional[str] = None
    created_at: datetime
    likes: int = 0
    dislikes: int = 0
    my_reaction: Optional[str] = None


class PostDetailResponse(BaseModel):
    post: PostOut
    comments: list[CommentOut]
