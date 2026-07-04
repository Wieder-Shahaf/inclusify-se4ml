"""T-A3.8 (raised by the T-A3.1 audit) — security headers on every response."""
import pytest


@pytest.mark.asyncio
async def test_security_headers_present(test_client):
    resp = await test_client.get("/health")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"


@pytest.mark.asyncio
async def test_security_headers_on_errors_too(test_client):
    resp = await test_client.get("/api/v1/users/me/history/not-a-uuid")
    assert resp.status_code != 200
    assert resp.headers["x-content-type-options"] == "nosniff"
