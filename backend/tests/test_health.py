import pytest


@pytest.mark.asyncio
async def test_model_health_reports_available_when_provider_is_mock(test_client, monkeypatch):
    """Bug #51: with LLM_PROVIDER=mock, /api/v1/health/model must report the
    model as available without probing VLLM_URL — mock analysis works fully
    offline, so pinging a real (usually unset/unreachable) vLLM endpoint
    produced a false "AI model offline" banner in the UI.
    """
    from app.core.config import settings
    import httpx

    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")

    # Only fail on the vLLM probe itself — httpx.AsyncClient.get is also the
    # method the ASGI test_client fixture uses to make *this* request, so a
    # blanket patch would break the test client along with the real target.
    original_get = httpx.AsyncClient.get

    async def _fail_if_vllm_probed(self, url, *args, **kwargs):
        if "/v1/models" in str(url):
            raise AssertionError("model_health_check must not probe vLLM when LLM_PROVIDER=mock")
        return await original_get(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "get", _fail_if_vllm_probed)

    response = await test_client.get("/api/v1/health/model")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "available"


@pytest.mark.asyncio
async def test_model_health_infers_from_breaker_when_scale_to_zero(test_client, monkeypatch):
    """Cost guardrail: with a serverless (Modal) vLLM that scales the GPU to zero,
    /api/v1/health/model must NOT poll /v1/models (the analyze page hits it every
    30s — polling would pin the GPU warm 24/7). With MODEL_SCALE_TO_ZERO=True it
    reports availability inferred from the circuit breaker instead.
    """
    from app.core.config import settings
    import httpx

    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")
    monkeypatch.setattr(settings, "MODEL_SCALE_TO_ZERO", True)

    original_get = httpx.AsyncClient.get

    async def _fail_if_vllm_probed(self, url, *args, **kwargs):
        if "/v1/models" in str(url):
            raise AssertionError("must not probe vLLM when MODEL_SCALE_TO_ZERO=True")
        return await original_get(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "get", _fail_if_vllm_probed)

    response = await test_client.get("/api/v1/health/model")
    assert response.status_code == 200
    assert response.json()["status"] == "available"


@pytest.mark.asyncio
async def test_health_returns_200_with_db_connected(test_client):
    """Health endpoint returns 200 when DB is reachable"""
    response = await test_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"


@pytest.mark.asyncio
async def test_health_includes_pool_stats(test_client):
    """Health response includes pool statistics"""
    response = await test_client.get("/health")
    data = response.json()
    assert "pool" in data
    assert "size" in data["pool"]
    assert "free" in data["pool"]
    assert "min" in data["pool"]
    assert "max" in data["pool"]


@pytest.mark.asyncio
async def test_health_includes_version(test_client):
    """Health response includes version information"""
    response = await test_client.get("/health")
    data = response.json()
    assert "version" in data
    assert "commit" in data["version"]
    assert "build_time" in data["version"]


@pytest.mark.asyncio
async def test_health_db_latency_present(test_client):
    """Health response includes DB latency measurement"""
    response = await test_client.get("/health")
    data = response.json()
    assert "components" in data
    assert "database" in data["components"]
    assert "latency_ms" in data["components"]["database"]
