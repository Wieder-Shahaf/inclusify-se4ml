"""
Application settings loaded from environment variables.

Settings hierarchy:
1. Environment variables (highest priority)
2. .env file
3. Default values
"""
import os
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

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

    # Forum anti-spam (FR-C8, AC-C4): per-user rate cap, cross-scope burst guard,
    # and media size cap — see app/modules/forum/antispam.py (T-C2.3).
    FORUM_RATE_LIMIT_PER_MIN: int = 10
    FORUM_BURST_LIMIT: int = 20
    FORUM_BURST_WINDOW_S: int = 10
    FORUM_MEDIA_MAX_BYTES: int = 50 * 1024 * 1024

    # JWT Configuration
    JWT_SECRET: str = "dev-secret-change-in-production"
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
    # Forum moderation sits on the user's submit path, so its classify call gets
    # a SHORT wall-clock bound (not the 120s analysis timeout). On exceeding it
    # — e.g. a Modal GPU cold start — classify fails open to the lexicon so the
    # request returns fast and the post is never lost to a client disconnect.
    MODERATION_TIMEOUT_S: float = 8.0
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
    QUEUE_WORKER_MAX_JOBS: int = 3

    # Azure Blob Storage
    AZURE_STORAGE_CONNECTION_STRING: str = ""
    AZURE_STORAGE_CONTAINER: str = "texts"

    # Google OAuth Configuration
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    FRONTEND_URL: str = "http://localhost:3000"

    # Email (Resend)
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "Inclusify <onboarding@resend.dev>"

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


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()


settings = get_settings()
