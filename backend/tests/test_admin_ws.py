"""Tests for admin WebSocket endpoint (D-05)."""
import pytest
from unittest.mock import AsyncMock, MagicMock
from jose import jwt
from app.modules.admin.router import AdminWSManager


# JWT config matching project's auth/deps.py. CONTRACT-WS-TICKET (M6): the WS
# handshake takes a short-lived ticket (aud=fastapi-users:ws), not the 30-day
# access token — mint tickets directly here rather than going through the
# real /ws-ticket endpoint.
JWT_SECRET = "test-secret"
JWT_ALG = "HS256"
JWT_AUDIENCE = "fastapi-users:ws"


def _make_ticket(role: str, sub: str = "user1") -> str:
    return jwt.encode(
        {"sub": sub, "role": role, "aud": JWT_AUDIENCE},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )


@pytest.mark.asyncio
async def test_broadcast_sends_to_all_connections():
    mgr = AdminWSManager()
    ws1 = MagicMock()
    ws1.send_json = AsyncMock()
    ws2 = MagicMock()
    ws2.send_json = AsyncMock()
    mgr.connections.extend([ws1, ws2])
    await mgr.broadcast({"event": "new_analysis"})
    ws1.send_json.assert_awaited_once_with({"event": "new_analysis"})
    ws2.send_json.assert_awaited_once_with({"event": "new_analysis"})


@pytest.mark.asyncio
async def test_broadcast_removes_dead_connections():
    mgr = AdminWSManager()
    good = MagicMock()
    good.send_json = AsyncMock()
    bad = MagicMock()
    bad.send_json = AsyncMock(side_effect=RuntimeError("dead"))
    mgr.connections.extend([good, bad])
    await mgr.broadcast({"event": "x"})
    assert good in mgr.connections
    assert bad not in mgr.connections


@pytest.mark.asyncio
async def test_ws_closes_4001_when_ticket_missing(monkeypatch):
    """WS endpoint closes with 4001 when no ticket provided."""
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr("app.modules.admin.router.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    client = TestClient(app)
    with pytest.raises(Exception) as exc_info:
        with client.websocket_connect("/api/v1/admin/ws"):
            pass
    assert getattr(exc_info.value, "code", None) == 4001 or "4001" in str(exc_info.value)


@pytest.mark.asyncio
async def test_ws_closes_4001_when_ticket_invalid(monkeypatch):
    """WS endpoint closes with 4001 when the ticket JWT is malformed."""
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr("app.modules.admin.router.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    client = TestClient(app)
    with pytest.raises(Exception) as exc_info:
        with client.websocket_connect("/api/v1/admin/ws?ticket=garbage"):
            pass
    assert getattr(exc_info.value, "code", None) == 4001 or "4001" in str(exc_info.value)


@pytest.mark.asyncio
async def test_ws_closes_4001_when_ticket_has_wrong_audience(monkeypatch):
    """CONTRACT-WS-TICKET: a normal 30-day access token (aud=fastapi-users:auth)
    must be rejected here — only a ws-scoped ticket is accepted."""
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr("app.modules.admin.router.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    access_token = jwt.encode(
        {"sub": "user1", "role": "site_admin", "aud": "fastapi-users:auth"},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    client = TestClient(app)
    with pytest.raises(Exception) as exc_info:
        with client.websocket_connect(f"/api/v1/admin/ws?ticket={access_token}"):
            pass
    assert getattr(exc_info.value, "code", None) == 4001 or "4001" in str(exc_info.value)


@pytest.mark.asyncio
async def test_ws_connects_even_if_original_access_token_is_revoked(monkeypatch):
    """CONTRACT-WS-TICKET: revocation is intentionally not checked for tickets
    (meaningless at a 60s TTL) — a valid ticket connects even when the
    denylist would have blocked the original 30-day access token."""
    from fastapi.testclient import TestClient
    import app.core.redis as redis_module
    from app.main import app

    monkeypatch.setattr("app.modules.admin.router.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    ticket = _make_ticket("site_admin")

    class _FakeDenylist:
        async def is_revoked(self, t):
            return True  # everything looks revoked

    monkeypatch.setattr(redis_module, "redis_manager", _FakeDenylist())
    client = TestClient(app)
    with client.websocket_connect(f"/api/v1/admin/ws?ticket={ticket}"):
        pass  # no exception raised == the handshake succeeded


@pytest.mark.asyncio
async def test_ws_closes_4003_when_non_admin(monkeypatch):
    """WS endpoint closes with 4003 when role is not site_admin."""
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr("app.modules.admin.router.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    ticket = _make_ticket("user")
    client = TestClient(app)
    with pytest.raises(Exception) as exc_info:
        with client.websocket_connect(f"/api/v1/admin/ws?ticket={ticket}"):
            pass
    assert getattr(exc_info.value, "code", None) == 4003 or "4003" in str(exc_info.value)


@pytest.mark.asyncio
async def test_ws_ticket_endpoint_requires_auth():
    """POST /ws-ticket needs a real bearer access token."""
    from httpx import AsyncClient, ASGITransport
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/admin/ws-ticket")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_ws_ticket_endpoint_mints_ws_scoped_ticket(monkeypatch):
    """POST /ws-ticket returns a short-lived ticket carrying the caller's
    sub/role, scoped to aud=fastapi-users:ws (CONTRACT-WS-TICKET)."""
    from httpx import AsyncClient, ASGITransport
    from app.main import app

    monkeypatch.setattr("app.modules.admin.router.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    monkeypatch.setattr("app.auth.deps.settings", MagicMock(JWT_SECRET=JWT_SECRET))
    monkeypatch.setattr("app.auth.deps.is_token_revoked", AsyncMock(return_value=False))
    access_token = jwt.encode(
        {"sub": "user1", "role": "site_admin", "aud": "fastapi-users:auth"},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/admin/ws-ticket", headers={"Authorization": f"Bearer {access_token}"}
        )
    assert resp.status_code == 200
    ticket = resp.json()["ticket"]
    payload = jwt.decode(ticket, JWT_SECRET, algorithms=[JWT_ALG], audience="fastapi-users:ws")
    assert payload["sub"] == "user1"
    assert payload["role"] == "site_admin"
