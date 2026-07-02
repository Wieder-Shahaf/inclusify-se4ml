"""Tests for the CORS allowlist (NFR-X2 / AC-A4, T-A3.2).

Covers: allowed origin gets the exact Access-Control-Allow-Origin echo,
a disallowed origin gets no allow-origin header at all, the response never
combines a wildcard origin with credentials, and preflight responses carry
Access-Control-Max-Age.
"""
import pytest

from app.main import _resolve_allowed_origins

ALLOWED_ORIGIN = "http://localhost:3000"
DISALLOWED_ORIGIN = "http://evil.example.com"


@pytest.mark.asyncio
async def test_allowed_origin_is_echoed(test_client):
    resp = await test_client.get("/health", headers={"Origin": ALLOWED_ORIGIN})
    assert resp.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN


@pytest.mark.asyncio
async def test_disallowed_origin_gets_no_allow_origin_header(test_client):
    resp = await test_client.get("/health", headers={"Origin": DISALLOWED_ORIGIN})
    assert "access-control-allow-origin" not in resp.headers


@pytest.mark.asyncio
async def test_simple_response_never_combines_wildcard_with_credentials(test_client):
    resp = await test_client.get("/health", headers={"Origin": ALLOWED_ORIGIN})
    assert resp.headers.get("access-control-allow-origin") != "*"
    if resp.headers.get("access-control-allow-credentials") == "true":
        assert resp.headers.get("access-control-allow-origin") != "*"


@pytest.mark.asyncio
async def test_preflight_never_combines_wildcard_with_credentials(test_client):
    resp = await test_client.options(
        "/api/v1/config",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN
    assert resp.headers.get("access-control-allow-credentials") == "true"
    assert resp.headers.get("access-control-allow-origin") != "*"


@pytest.mark.asyncio
async def test_preflight_disallowed_origin_gets_no_allow_origin_header(test_client):
    resp = await test_client.options(
        "/api/v1/config",
        headers={
            "Origin": DISALLOWED_ORIGIN,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in resp.headers


@pytest.mark.asyncio
async def test_preflight_carries_max_age(test_client):
    resp = await test_client.options(
        "/api/v1/config",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-max-age") is not None
    assert 0 < int(resp.headers["access-control-max-age"]) <= 3600


# --- Origin-parsing fail-safe (unit-level, no app/network needed) ---

def test_resolve_origins_empty_falls_back_to_dev_defaults():
    assert _resolve_allowed_origins("") == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def test_resolve_origins_wildcard_only_falls_back_to_dev_defaults():
    assert _resolve_allowed_origins("*") == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def test_resolve_origins_strips_wildcard_but_keeps_explicit_origins():
    result = _resolve_allowed_origins("https://a.example.com,*,https://b.example.com")
    assert "*" not in result
    assert result == ["https://a.example.com", "https://b.example.com"]


def test_resolve_origins_passes_through_explicit_list():
    assert _resolve_allowed_origins("https://a.example.com") == ["https://a.example.com"]
