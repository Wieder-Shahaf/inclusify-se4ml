"""Admin API router with protected endpoints.

Phase 6: Admin & Analytics
Requirements: ADMIN-01 (analytics), ADMIN-02 (user/org management)

All endpoints require site_admin role (403 for non-admins).
"""
import asyncio
import json
import logging
import time
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, HTTPException, status, WebSocket, WebSocketDisconnect
from jose import jwt, JWTError

from app.auth.deps import get_current_user_from_token, require_admin, resolve_site_admin_role
from app.core.config import settings
from .schemas import (
    AnalyticsResponse,
    UsersListResponse,
    ActivityResponse,
    ModelMetricsResponse,
    FrequencyTrendsResponse,
    FeedbackListResponse,
    RoleUpdateRequest,
    RoleUpdateResponse,
)
from . import queries

logger = logging.getLogger(__name__)


# CONTRACT-WS — per-user real-time channel protocol.
# Every message is a JSON envelope: {"event": <str>, ...payload}.
#   Epic B: {"event":"report_ready","document_id":..,"report_id":..}
#   Epic C: {"event":"dm","from":..,"text":..}  /  {"event":"reaction",...}
# Cross-replica delivery: send_to_user publishes to WS_USER_CHANNEL; every
# replica's subscriber delivers to its locally-connected sockets for that user.
# Redis optional — without it, delivery is local-only (single replica).
WS_USER_CHANNEL = "ws:user_notify"


def report_ready_event(document_id, report_id=None) -> dict:
    """Build the report_ready envelope (CONTRACT-WS). Worker emits this on job done."""
    return {
        "event": "report_ready",
        "document_id": str(document_id),
        "report_id": str(report_id) if report_id else None,
    }


async def publish_to_user(redis_client, user_id, message: dict) -> bool:
    """Publish a per-user envelope to the WS channel. Usable by any process
    (e.g. the queue worker) holding a redis client. Returns False if no redis."""
    if redis_client is None:
        return False
    await redis_client.publish(
        WS_USER_CHANNEL, json.dumps({"user_id": str(user_id), "message": message})
    )
    return True


class AdminWSManager:
    """WebSocket manager: admin broadcast (unchanged) + per-user channels (CONTRACT-WS)."""

    def __init__(self):
        self.connections: list[WebSocket] = []                 # admin broadcast
        self.user_connections: dict[str, set[WebSocket]] = {}  # user_id -> sockets on THIS replica
        self._redis = None
        self._subscriber_task = None

    # --- admin broadcast (unchanged) ---
    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.connections.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.connections:
            self.connections.remove(ws)

    async def broadcast(self, message: dict):
        dead = []
        for ws in self.connections:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            if ws in self.connections:
                self.connections.remove(ws)

    # --- per-user channels (CONTRACT-WS) ---
    async def connect_user(self, ws: WebSocket, user_id: str, redis_client=None):
        await ws.accept()
        self.user_connections.setdefault(user_id, set()).add(ws)
        if redis_client is not None:
            self._ensure_subscriber(redis_client)

    def disconnect_user(self, ws: WebSocket, user_id: str):
        socks = self.user_connections.get(user_id)
        if socks:
            socks.discard(ws)
            if not socks:
                self.user_connections.pop(user_id, None)

    def is_online(self, user_id: str) -> bool:
        """Presence ('Active now'): does this user have a live per-user socket
        on this replica? ponytail: single-replica truth — swap for a Redis
        presence set if the deploy ever fans out across replicas."""
        return bool(self.user_connections.get(user_id))

    async def _deliver_local(self, user_id: str, message: dict):
        dead = []
        for ws in list(self.user_connections.get(user_id, ())):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect_user(ws, user_id)

    async def send_to_user(self, user_id: str, message: dict):
        """Deliver an event envelope to one user across all replicas."""
        if self._redis is not None:
            await publish_to_user(self._redis, user_id, message)  # subscriber delivers (incl. here)
        else:
            await self._deliver_local(user_id, message)           # single-replica fallback

    def _ensure_subscriber(self, redis_client):
        if self._subscriber_task is None:
            self._redis = redis_client
            self._subscriber_task = asyncio.create_task(self._run_subscriber())

    async def _run_subscriber(self):
        try:
            pubsub = self._redis.pubsub()
            await pubsub.subscribe(WS_USER_CHANNEL)
            async for msg in pubsub.listen():
                if msg.get("type") != "message":
                    continue
                try:
                    data = json.loads(msg["data"])
                    await self._deliver_local(data["user_id"], data["message"])
                except Exception:
                    logger.warning("WS subscriber: bad message", exc_info=True)
        except Exception:
            # ponytail: lazy restart on next connect; delivery degrades to local-only.
            logger.warning("WS Redis subscriber stopped — per-user delivery is local-only", exc_info=True)
            self._subscriber_task = None


ws_manager = AdminWSManager()

router = APIRouter()


def _verify_db_pool(request: Request):
    """Verify that DB pool is initialized, else raise 503."""
    if not getattr(request.app.state, "db_pool", None):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database not available"
        )
    return request.app.state.db_pool


@router.get("/analytics", response_model=AnalyticsResponse)
async def get_analytics(
    request: Request,
    user: dict = Depends(require_admin),
    days: int = Query(default=30, ge=1, le=365, description="Time range in days")
):
    """Get KPI metrics for admin dashboard."""
    pool = _verify_db_pool(request)
    async with pool.acquire() as conn:
        return await queries.get_analytics_kpis(conn, days)


@router.get("/users", response_model=UsersListResponse)
async def list_users(
    request: Request,
    user: dict = Depends(require_admin),
    page: int = Query(default=1, ge=1, le=100_000, description="Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page"),
    search: str = Query(default=None, max_length=100, description="Email search filter"),
    institution: str = Query(default=None, max_length=200, description="Filter by institution (partial match)"),
    min_analyses: int = Query(default=None, ge=0, le=1_000_000, description="Filter users with at least N analyses"),
):
    """Get paginated list of users with optional filters."""
    pool = _verify_db_pool(request)
    async with pool.acquire() as conn:
        users, total = await queries.get_users_paginated(
            conn, page, page_size, search, institution, min_analyses
        )
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        return {
            "users": users,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages
        }


@router.patch("/users/{user_id}/role", response_model=RoleUpdateResponse)
async def update_user_role(
    user_id: UUID,
    body: RoleUpdateRequest,
    request: Request,
    user: dict = Depends(require_admin),
):
    """Change a user's role (promote to site_admin or demote to user).

    Admins cannot change their own role — prevents accidentally locking
    the last admin out of the dashboard.

    Note: roles are embedded in JWT claims at login, so the affected user
    sees their new permissions on their next login / token refresh.
    """
    if str(user_id) == str(user.get("sub")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own role",
        )
    pool = _verify_db_pool(request)
    async with pool.acquire() as conn:
        updated = await queries.update_user_role(conn, str(user_id), body.role)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return updated


@router.get("/model-metrics", response_model=ModelMetricsResponse)
async def get_model_metrics(
    request: Request,
    user: dict = Depends(require_admin),
    days: int = Query(default=30, ge=1, le=365, description="Time range in days")
):
    """Get vLLM model performance KPIs for admin dashboard."""
    pool = _verify_db_pool(request)
    async with pool.acquire() as conn:
        return await queries.get_model_metrics_kpis(conn, days)


@router.get("/frequency-trends", response_model=FrequencyTrendsResponse)
async def get_frequency_trends(
    request: Request,
    user: dict = Depends(require_admin),
    days: int = Query(default=30, ge=1, le=365, description="Time range in days"),
):
    """Get label frequency trends for admin dashboard."""
    pool = _verify_db_pool(request)
    async with pool.acquire() as conn:
        trends = await queries.get_label_frequency_trends(conn, days)
    return {"trends": trends, "days": days}


@router.get("/activity", response_model=ActivityResponse)
async def get_recent_activity(
    request: Request,
    user: dict = Depends(require_admin),
    page: int = Query(default=1, ge=1, le=100_000, description="Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page"),
    days: int = Query(default=30, ge=1, le=365, description="Time range in days")
):
    """Get recent analysis activity for admin dashboard."""
    pool = _verify_db_pool(request)
    async with pool.acquire() as conn:
        activity, total = await queries.get_recent_activity(conn, page, page_size, days)
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        return {
            "activity": activity,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages
        }


@router.get("/feedback", response_model=FeedbackListResponse)
async def list_feedback(
    request: Request,
    user: dict = Depends(require_admin),
    page: int = Query(default=1, ge=1, le=100_000, description="Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page"),
    vote: str = Query(default=None, description="Filter by vote: 'up' or 'down'"),
):
    """Get paginated list of user feedback votes on analysis flags.

    Returns empty results gracefully when the DB schema hasn't been migrated yet
    (new feedback columns may not exist in older deployments).
    """
    pool = _verify_db_pool(request)
    try:
        async with pool.acquire() as conn:
            items, total, total_helpful, total_false_positive = await queries.get_feedback_paginated(
                conn, page, page_size, vote_filter=vote
            )
            total_pages = (total + page_size - 1) // page_size if total > 0 else 0
            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": total_pages,
                "total_helpful": total_helpful,
                "total_false_positive": total_false_positive,
            }
    except Exception:
        import logging
        logging.getLogger(__name__).warning(
            "feedback query failed — DB schema may need migration"
        )
        return {
            "items": [], "total": 0, "page": page,
            "page_size": page_size, "total_pages": 0,
            "total_helpful": 0, "total_false_positive": 0,
        }


# CONTRACT-WS-TICKET (M6): WS auth can't carry an Authorization header, and
# the 30-day access token was previously passed in the query string instead
# (logged in URLs/proxies/browser history). A ticket is a short-lived (60s),
# purpose-scoped (aud=fastapi-users:ws — rejected on every HTTP route, and
# HTTP tokens are rejected here by the same audience check) JWT minted just
# before connecting; the short TTL is the guard, so no revocation store is
# needed for it.
WS_TICKET_TTL_S = 60


@router.post("/ws-ticket")
async def issue_ws_ticket(user: dict = Depends(get_current_user_from_token)):
    """Mint a short-lived ticket for the query-string WS handshake (M6)."""
    ticket = jwt.encode(
        {
            "sub": user.get("sub"),
            "role": user.get("role"),
            "aud": "fastapi-users:ws",
            "exp": time.time() + WS_TICKET_TTL_S,
        },
        settings.JWT_SECRET,
        algorithm="HS256",
    )
    return {"ticket": ticket}


@router.websocket("/ws")
async def admin_ws(websocket: WebSocket, ticket: str = None):
    """WebSocket endpoint for admin real-time updates.

    Authenticates via a short-lived ticket in the query param (Depends() does
    not work in WS handlers; see CONTRACT-WS-TICKET). Closes with 4001 on
    missing/invalid ticket, 4003 on non-admin role.
    """
    if not ticket:
        await websocket.close(code=4001)
        return
    try:
        payload = jwt.decode(
            ticket,
            settings.JWT_SECRET,
            algorithms=["HS256"],
            audience="fastapi-users:ws",
        )
    except JWTError:
        await websocket.close(code=4001)
        return
    role = payload.get("role")
    # M4: the ticket's role is only as fresh as the access token it was minted
    # from — re-check site_admin against the DB (see resolve_site_admin_role).
    pool = getattr(websocket.app.state, "db_pool", None)
    role = await resolve_site_admin_role(pool, payload.get("sub"), role)
    if role != "site_admin":
        await websocket.close(code=4003)
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep-alive: ignore any messages from client
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


@router.websocket("/ws/user")
async def user_ws(websocket: WebSocket, ticket: str = None):
    """Per-user real-time channel (CONTRACT-WS): report_ready, DMs, notifications.

    Any authenticated user, via a short-lived ticket in the query param (see
    CONTRACT-WS-TICKET). Closes 4001 on missing/invalid ticket. Messages are
    delivered only to the matching user, across replicas (Redis pub/sub when
    available).
    """
    if not ticket:
        await websocket.close(code=4001)
        return
    try:
        payload = jwt.decode(
            ticket,
            settings.JWT_SECRET,
            algorithms=["HS256"],
            audience="fastapi-users:ws",
        )
    except JWTError:
        await websocket.close(code=4001)
        return
    user_id = payload.get("sub")
    if not user_id:
        await websocket.close(code=4001)
        return

    redis_client = getattr(getattr(websocket.app.state, "redis", None), "client", None)
    await ws_manager.connect_user(websocket, user_id, redis_client)
    try:
        while True:
            await websocket.receive_text()  # keep-alive
    except WebSocketDisconnect:
        ws_manager.disconnect_user(websocket, user_id)
