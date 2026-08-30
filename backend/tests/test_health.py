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
async def test_health_excludes_pool_stats(test_client):
    """L1: health response no longer leaks pool statistics — nothing reads them."""
    response = await test_client.get("/health")
    data = response.json()
    assert "pool" not in data


@pytest.mark.asyncio
async def test_health_excludes_version(test_client):
    """L1: health response no longer leaks build/commit info."""
    response = await test_client.get("/health")
    data = response.json()
    assert "version" not in data


@pytest.mark.asyncio
async def test_health_db_latency_present(test_client):
    """Health response includes DB latency measurement"""
    response = await test_client.get("/health")
    data = response.json()
    assert "components" in data
    assert "database" in data["components"]
    assert "latency_ms" in data["components"]["database"]


@pytest.mark.asyncio
async def test_startup_does_not_wait_on_the_docling_warm_up(monkeypatch):
    """A warm-up that never returns must not hold the lifespan open.

    The weights are baked into the image, so this path only runs with a cold
    cache — and then it fetches from the Hugging Face Hub. An unreachable Hub
    raises and is caught; a *throttled* one raises nothing and simply crawls,
    which once left the backend 502-ing every route, /health included, for 25
    minutes because uvicorn never finished startup.

    A timeout would not be enough: the warm-up runs in a thread via
    run_in_executor, which is not cancellable, so a bounded await would return
    while the work carried on unsupervised. It must not be awaited at all.
    """
    import asyncio

    from app import main as app_main

    started = asyncio.Event()

    async def _hangs_forever():
        started.set()
        await asyncio.sleep(3600)

    monkeypatch.setattr(app_main, "warm_up_docling", _hangs_forever)

    async def _run_startup():
        async with app_main.lifespan(app_main.app):
            # Inside the lifespan == uvicorn would be serving by now.
            await asyncio.sleep(0)  # let the background task actually start
            assert started.is_set(), "the warm-up was never scheduled"
            task = app_main.app.state.docling_warmup
            assert not task.done(), "the warm-up should still be running in the background"
            return True

    loop = asyncio.get_running_loop()
    t0 = loop.time()
    try:
        await asyncio.wait_for(_run_startup(), timeout=20)
    except asyncio.TimeoutError:
        pytest.fail("startup blocked on the warm-up instead of backgrounding it")
    elapsed = loop.time() - t0

    assert elapsed < 10, f"startup took {elapsed:.1f}s with a warm-up that never returns"

    # Shutdown must request cancellation rather than leave the task pending —
    # but must not await it: the real warm-up's run_in_executor future cannot be
    # cancelled once its thread has started, so awaiting would block shutdown on
    # exactly the work we refused to block startup on. So assert the request was
    # made, not that the task has finished unwinding.
    task = app_main.app.state.docling_warmup
    assert task.cancelling() > 0 or task.done(), \
        "shutdown left the warm-up task pending without requesting cancellation"
