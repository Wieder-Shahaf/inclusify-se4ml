"""
Application settings loaded from environment variables.

Settings hierarchy:
1. Environment variables (highest priority)
2. .env file
3. Default values
"""
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# C1: values that must never be an accepted JWT_SECRET — the empty string
# (what an unset ${JWT_SECRET:-} interpolates to) and the two placeholder
# defaults ever published in this repo/CI.
_WEAK_JWT_SECRETS = {"", "dev-secret-change-in-production", "ci-secret-change-in-production"}

# Resolve .env regardless of where uvicorn is invoked from.
# Priority: backend/.env → project-root/.env → no file (env vars only)
_THIS_DIR = Path(__file__).resolve().parent          # backend/app/core/
_BACKEND_DIR = _THIS_DIR.parent.parent               # backend/
_ROOT_ENV = _BACKEND_DIR.parent / ".env"             # Inclusify/.env
_LOCAL_ENV = _BACKEND_DIR / ".env"                   # backend/.env  (optional override)
_ENV_FILES = [str(p) for p in (_LOCAL_ENV, _ROOT_ENV) if p.exists()]


class Settings(BaseSettings):
    """Application settings with env var support."""

    # Added extra="ignore" to prevent Pydantic from crashing on unknown variables
    model_config = SettingsConfigDict(
        env_file=_ENV_FILES or None,
        case_sensitive=True,
        extra="ignore",
    )

    # Feature flags (NFR-X9): gate P2-only features in both API and UI via the
    # single GET /api/v1/config capability check. Both default True — queue
    # and forum are both fully built and live on main (PRs #31-#35).
    FEATURE_QUEUE: bool = True
    FEATURE_FORUM: bool = True

    # H4: per-IP cap on /upload/batch (an unauthenticated-friendly, expensive
    # endpoint). 0 disables it — the CI queue-stress test hammers this endpoint
    # from one IP by design and sets this to 0. Other endpoint rate limits
    # (upload, analyze, forgot-password, contact) are module constants; this is
    # the one that legitimately needs to vary per environment.
    RATE_LIMIT_BATCH_PER_MIN: int = 10

    # Forum anti-spam (FR-C8, AC-C4): per-user rate cap, cross-scope burst guard,
    # and media size cap — see app/modules/forum/antispam.py (T-C2.3).
    FORUM_RATE_LIMIT_PER_MIN: int = 10
    FORUM_BURST_LIMIT: int = 20
    FORUM_BURST_WINDOW_S: int = 10
    FORUM_MEDIA_MAX_BYTES: int = 50 * 1024 * 1024

    # JWT Configuration. No usable default on purpose — see _guard_jwt_secret
    # below, which hard-fails startup on an empty/weak value.
    JWT_SECRET: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 43200  # 30 days — matches localStorage expiry in OAuth callback
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # Redis Configuration
    REDIS_URL: str = "redis://localhost:6379"

    # vLLM Configuration
    VLLM_URL: str = "http://localhost:8001"
    # Bearer token for the vLLM server (--api-key). Empty = no Authorization
    # header (e.g. local dev against an unauthenticated server).
    VLLM_API_KEY: str = ""
    VLLM_TIMEOUT: float = 120.0
    VLLM_CIRCUIT_FAIL_MAX: int = 3
    VLLM_CIRCUIT_RESET_TIMEOUT: int = 60
    VLLM_MODEL_NAME: str = "inclusify"
    # Base model (no LoRA) served by the same vLLM process (--enable-lora exposes
    # both IDs). Forum moderation classifies against the BASE model: the inclusify
    # LoRA is fine-tuned for structured span detection and degrades a yes/no
    # moderation prompt. Confirmed live via GET /v1/models on the Modal endpoint.
    VLLM_BASE_MODEL_NAME: str = "Qwen/Qwen2.5-3B-Instruct"
    # Forum moderation sits on the user's submit path and is FAIL-CLOSED: a
    # post/comment/DM is only approved on a real HTTP 200 verdict from vLLM.
    # So this bound must OUT-WAIT a scale-to-zero GPU cold start (~2-3 min on
    # Modal), not cut it short. At the old 8s every first write after idle
    # timed out, fell open to "ok", and published unchecked.
    # Ceiling: nginx's proxy_read_timeout is 300s (see nginx/nginx.conf), so
    # stay under it — otherwise the edge 504s before the backend can answer.
    MODERATION_TIMEOUT_S: float = 240.0
    # Per-call cap for the optional post-analysis suggestion regeneration.
    # These run sequentially per finding AFTER the model is already warm, so a
    # few seconds each is normal — without this cap they inherit VLLM_TIMEOUT
    # (240s for Modal cold starts) and one hung call stalls the job for minutes.
    SUGGESTION_TIMEOUT_S: float = 30.0
    # Overall cap for one document's sentence-analysis fan-out (the gather in
    # hybrid_detector). 180s fit the old interactive-only path but a real
    # 12-page paper is ~430 sentence calls / VLLM_MAX_CONCURRENT lanes — it
    # sat exactly on the 180s cliff and timed out into empty results. Queue
    # jobs dominate real usage and can afford the wait; the direct analyze
    # path worst-case outlives nginx's 300s read timeout, which only guests
    # pasting huge texts could hit.
    ANALYSIS_TIMEOUT_S: float = 420.0

    # Cap on ONE Docling conversion. Docling checks it between pages, so a
    # pathological PDF aborts with partial text instead of running until arq's
    # job_timeout (900s) reaps the job -- which does NOT stop the work, since
    # run_in_executor threads are not cancellable. Sized to leave room for
    # ANALYSIS_TIMEOUT_S inside the same job budget.
    DOCLING_TIMEOUT_S: float = 300.0

    # Hard ceiling on the text one /analyze request may carry. The detector
    # fans out one model call per sentence, so without this the only bound was
    # nginx's 50 MB body limit -- a single request bought ~1.25M model calls
    # (measured: 5 MB of text returned 200 after 39.5s). The largest document
    # the upload path accepts is 50 pages (~1,800 sentences, ~215k chars), so
    # this leaves better than 2x headroom over any real document.
    ANALYSIS_MAX_TEXT_CHARS: int = 500_000
    # Upper bound on the pre-split chunk list an upload may hand back to
    # /analyze; the 50-page ceiling produces low thousands at most.
    ANALYSIS_MAX_CHUNKS: int = 5_000
    # Max concurrent GPU calls across ALL users. Must match --max-num-seqs in vllm.service.
    # Current VM: T4 + Qwen2.5-3B, max-num-seqs=16. Raise when adding GPU capacity.
    VLLM_MAX_CONCURRENT: int = 16
    # When True, vLLM errors return a simulated response instead of None (for load testing only).
    VLLM_LOAD_TEST_MODE: bool = False
    # Modal serverless vLLM scales the GPU to zero when idle. When True, the
    # model-health endpoint infers availability from the circuit breaker instead
    # of pinging /v1/models — an on-timer poll would cold-start and then pin the
    # GPU warm 24/7 (~$430/mo). Leave False for an always-on vLLM (e.g. the T4 VM).
    MODEL_SCALE_TO_ZERO: bool = False

    # Analysis provider seam (CONTRACT-AGENT). "vllm" (default) = HybridDetector → vLLM;
    # "mock" = deterministic MockLLM (no GPU/keys) for local dev + concurrency tests.
    LLM_PROVIDER: str = "vllm"
    # Instant fallback to HybridDetector when the configured provider raises
    # (NFR-A3/AC-A5: a failed/absent provider must not break the analyze path).
    ANALYSIS_FALLBACK_TO_HYBRID: bool = True
    # Artificial per-call delay (ms) the mock provider sleeps to simulate model
    # latency — lets the queue stress test (T-B3.2) exercise scheduling/fairness.
    MOCK_LLM_DELAY_MS: int = 0
    # Max concurrent model calls per worker process (CONTRACT-SEM). Shared by the
    # document queue and forum moderation so neither starves the model. Match the
    # GPU's --max-num-seqs; with --scale worker=N the effective bound is N×this.
    QUEUE_MAX_CONCURRENT: int = 16
    # Max jobs a single worker pulls off Arq at once. This is the knob that makes
    # the queue *visible*: jobs beyond it stay unpicked, so they show as `queued`
    # in the personal area (queued→running→done) instead of everything jumping to
    # `running` at once. Kept below QUEUE_MAX_CONCURRENT so a picked-up job always
    # gets a model slot immediately (no job stuck "running" while waiting on the
    # semaphore). Raise for throughput; lower to make the queue more demonstrable.
    # ponytail: sized for the model-call phase (I/O bound, concurrency helps).
    # The extraction phase is CPU bound and does NOT: measured on 4 cores,
    # 3 concurrent Docling conversions take 3.7x as long each, so throughput is
    # flat and only latency suffers. Fine at 3 with DOCLING_TIMEOUT_S bounding
    # each conversion; if extraction latency ever matters, gate convert() behind
    # a 1-slot semaphore rather than lowering this and serialising the LLM phase too.
    QUEUE_WORKER_MAX_JOBS: int = 3

    # Azure Blob Storage
    AZURE_STORAGE_CONNECTION_STRING: str = ""
    AZURE_STORAGE_CONTAINER: str = "texts"

    # Google OAuth Configuration
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    FRONTEND_URL: str = "http://localhost:3000"

    # Database Configuration
    DATABASE_URL: Optional[str] = None

    # OpenTelemetry (T-F1.2, CONTRACT-OTEL). Empty = telemetry disabled — the
    # default for bare uvicorn/tests/CI. Compose dev points this at the
    # otel-collector service; exporters fail soft if it isn't actually up.
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""

    @model_validator(mode="after")
    def construct_database_url(self) -> "Settings":
        """Construct DATABASE_URL from PG* env vars if not set."""
        if self.DATABASE_URL is None:
            pg_host = os.environ.get("PGHOST")
            if pg_host:
                pg_port = os.environ.get("PGPORT", "5432")
                pg_db = os.environ.get("PGDATABASE", "inclusify")
                pg_user = os.environ.get("PGUSER", "postgres")
                pg_pass = os.environ.get("PGPASSWORD", "")

                self.DATABASE_URL = (
                    f"postgresql+asyncpg://{quote_plus(pg_user)}:{quote_plus(pg_pass)}@{pg_host}:{pg_port}/{pg_db}"
                )
            else:
                self.DATABASE_URL = "sqlite+aiosqlite:///./inclusify.db"
        return self

    @model_validator(mode="after")
    def _guard_jwt_secret(self) -> "Settings":
        """C1: JWT_SECRET signs access tokens, OAuth state, AND password-reset
        tokens — an empty or published-default value is a full auth bypass, so
        those hard-fail startup rather than run degraded. Length is only
        warned on, not enforced: the live course VM already has a secret of
        unknown length, and hard-failing on length could brick a working
        deployment over a value that was never the actual vulnerability.
        """
        if self.JWT_SECRET in _WEAK_JWT_SECRETS:
            raise RuntimeError(
                "JWT_SECRET is unset or a published default — set a real random "
                "secret (openssl rand -base64 48)."
            )
        if len(self.JWT_SECRET) < 32:
            logger.warning("JWT_SECRET is shorter than 32 characters — consider a longer secret.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()


settings = get_settings()
