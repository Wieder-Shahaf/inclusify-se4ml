"""Every paginated route rejects an out-of-range offset with 422, not 500.

Regression for the audit finding: offset and page carried only a lower bound,
so a value above 2**63 reached asyncpg, failed to encode as a bigint, and
surfaced as HTTP 500 on /users/me/history, /forum/posts, /forum/dm/{id} and
/admin/users. 2**62 returned a clean 200, which is what made the boundary the
integer encoder rather than anything in the app.
"""
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings

AUTH_PATCH = "app.auth.deps.jwt.decode"
USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_ID = "33333333-3333-3333-3333-333333333333"
OVERFLOW = 2 ** 63  # one past the top of a postgres bigint


def _authed(role="user"):
    return (
        patch(AUTH_PATCH, return_value={"sub": USER_ID, "role": role, "aud": "fastapi-users:auth"}),
        patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)),
    )


@pytest.mark.parametrize(
    "path,param",
    [
        ("/api/v1/users/me/history", "offset"),
        ("/api/v1/forum/posts", "offset"),
        (f"/api/v1/forum/dm/{OTHER_ID}", "offset"),
        ("/api/v1/admin/users", "page"),
        ("/api/v1/admin/activity", "page"),
        ("/api/v1/admin/feedback", "page"),
    ],
)
@pytest.mark.asyncio
async def test_overflow_offset_is_422(test_client, monkeypatch, path, param):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    p1, p2 = _authed(role="site_admin")
    with p1, p2, patch(
        "app.auth.deps.resolve_site_admin_role", AsyncMock(return_value="site_admin")
    ):
        resp = await test_client.get(
            path, params={param: OVERFLOW}, headers={"Authorization": "Bearer t"}
        )
    assert resp.status_code == 422, f"{path}?{param}={OVERFLOW} returned {resp.status_code}"


@pytest.mark.asyncio
async def test_in_range_offset_still_works(test_client, monkeypatch):
    """The bound must not break ordinary pagination."""
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.get(
            "/api/v1/forum/posts", params={"offset": 20}, headers={"Authorization": "Bearer t"}
        )
    assert resp.status_code == 200
