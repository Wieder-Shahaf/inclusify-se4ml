import asyncio
import logging
import os
from contextlib import asynccontextmanager

from app.core.logging_config import configure_logging

# Structured/JSON logging (LOG_FORMAT=json in compose) so the Grafana "Logs"
# dashboard can filter by user_id/run_id. Runs before other imports so their
# module-level loggers inherit the root handler.
configure_logging("inclusify-backend")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.modules.ingestion import router as ingestion_router
from app.modules.ingestion.service import warm_up_docling
from app.core.blob_storage import ensure_container
from app.modules.analysis import router as analysis_router
from app.modules.admin import router as admin_router
from app.modules.profile import router as profile_router
from app.modules.contact import router as contact_router
from app.modules.feedback import router as feedback_router
from app.modules.documents import router as documents_router
from app.modules.forum import router as forum_router
from app.routers.health import router as health_router
from app.core.config import settings
from app.core.telemetry import setup_telemetry
from app.db.connection import create_pool
from app.core.redis import init_redis, close_redis
from app.auth.users import (
    auth_router,
    register_router,
    users_router,
    create_db_and_tables,
)
from app.auth.password_reset import router as password_reset_router
from app.auth.oauth import google_oauth_router

logger = logging.getLogger(__name__)


async def _migrate_feedback_table(pool) -> None:
    """Idempotent: ensure feedback table has the per-flag vote columns.

    Safe to run on every startup — uses ADD COLUMN IF NOT EXISTS.
    Needed because the table was originally created with run_id NOT NULL
    and without vote/flagged_text/severity/start_idx/end_idx columns.
    """
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            # Drop NOT NULL on run_id so feedback can be submitted without a persisted run
            await conn.execute(
                "ALTER TABLE feedback ALTER COLUMN run_id DROP NOT NULL"
            )
            # Add per-flag context columns (idempotent)
            await conn.execute("""
                ALTER TABLE feedback
                  ADD COLUMN IF NOT EXISTS vote         TEXT CHECK (vote IN ('up','down')),
                  ADD COLUMN IF NOT EXISTS flagged_text TEXT,
                  ADD COLUMN IF NOT EXISTS severity     TEXT,
                  ADD COLUMN IF NOT EXISTS start_idx    INT,
                  ADD COLUMN IF NOT EXISTS end_idx      INT
            """)
        logger.info("Feedback table migration applied (idempotent)")
    except Exception as e:
        logger.warning("Feedback table migration skipped: %s", e)


async def _migrate_job_cancel_status(pool) -> None:
    """Idempotent: widen analysis_jobs.status CHECK to allow 'cancelled'
    (queue cancel feature). Drop+re-add so it is safe on every startup."""
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute("ALTER TABLE analysis_jobs DROP CONSTRAINT IF EXISTS analysis_jobs_status_check")
            await conn.execute(
                "ALTER TABLE analysis_jobs ADD CONSTRAINT analysis_jobs_status_check "
                "CHECK (status IN ('queued','running','done','failed','cancelled'))"
            )
        logger.info("analysis_jobs cancel-status migration applied (idempotent)")
    except Exception as e:
        logger.warning("analysis_jobs cancel-status migration skipped: %s", e)


async def _migrate_user_photo(pool) -> None:
    """Idempotent: ensure users.photo_url exists (profile avatar feature)."""
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS photo_url TEXT")
        logger.info("users.photo_url migration applied (idempotent)")
    except Exception as e:
        logger.warning("users.photo_url migration skipped: %s", e)


async def _migrate_dm_read_receipts(pool) -> None:
    """Idempotent: ensure direct_messages.read_at exists (DM read receipts)."""
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute("ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS read_at TIMESTAMP")
        logger.info("direct_messages.read_at migration applied (idempotent)")
    except Exception as e:
        logger.warning("direct_messages.read_at migration skipped: %s", e)


async def _migrate_dm_soft_delete(pool) -> None:
    """Idempotent: ensure direct_messages.deleted_by exists ("delete for me")."""
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute(
                "ALTER TABLE direct_messages "
                "ADD COLUMN IF NOT EXISTS deleted_by UUID[] NOT NULL DEFAULT '{}'"
            )
        logger.info("direct_messages.deleted_by migration applied (idempotent)")
    except Exception as e:
        logger.warning("direct_messages.deleted_by migration skipped: %s", e)


async def _migrate_analysis_run_score(pool) -> None:
    """Idempotent: ensure analysis_runs.score exists (clean-text score, migration 013)."""
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute(
                "ALTER TABLE analysis_runs "
                "ADD COLUMN IF NOT EXISTS score NUMERIC(5,2) "
                "CHECK (score IS NULL OR (score >= 0 AND score <= 100))"
            )
        logger.info("analysis_runs.score migration applied (idempotent)")
    except Exception as e:
        logger.warning("analysis_runs.score migration skipped: %s", e)


async def _migrate_one_active_job(pool) -> None:
    """Idempotent: at most one queued/running job per document (migration 014).

    Collapses any pre-existing duplicates first so the unique index can be
    built on a database that already has them.
    """
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute(
                """
                UPDATE analysis_jobs j
                   SET status = 'cancelled',
                       error_message = 'superseded by a newer job for the same document',
                       finished_at = COALESCE(j.finished_at, NOW())
                 WHERE j.status IN ('queued', 'running')
                   AND EXISTS (
                         SELECT 1 FROM analysis_jobs k
                          WHERE k.document_id = j.document_id
                            AND k.status IN ('queued', 'running')
                            AND (k.submitted_at, k.job_id) > (j.submitted_at, j.job_id)
                       )
                """
            )
            await conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_job_per_document "
                "ON analysis_jobs (document_id) WHERE status IN ('queued', 'running')"
            )
        logger.info("one-active-job-per-document migration applied (idempotent)")
    except Exception as e:
        logger.warning("one-active-job-per-document migration skipped: %s", e)


async def _migrate_forum_keyset_indexes(pool) -> None:
    """Idempotent: composite indexes for the forum's keyset paging (migration 017).

    The feed/comments/DM thread page by (created_at, id). Indexing that exact
    pair turns a page into a range scan whose cost is independent of how deep
    the reader has scrolled, which OFFSET can never be — it walks and discards
    every skipped row.
    """
    if pool is None:
        return
    statements = (
        "CREATE INDEX IF NOT EXISTS idx_forum_posts_keyset "
        "ON forum_posts (created_at DESC, post_id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_forum_comments_keyset "
        "ON forum_comments (post_id, created_at ASC, comment_id ASC)",
        "CREATE INDEX IF NOT EXISTS idx_dm_thread_keyset "
        "ON direct_messages (sender_id, recipient_id, created_at DESC, message_id DESC)",
    )
    try:
        async with pool.acquire(timeout=10.0) as conn:
            for sql in statements:
                await conn.execute(sql)
        logger.info("forum keyset indexes ensured (idempotent)")
    except Exception as e:
        logger.warning("forum keyset index migration skipped: %s", e)


async def _migrate_user_delete_cascade(pool) -> None:
    """Idempotent: deleting a user removes that user's data (migration 016).

    documents.user_id was ON DELETE SET NULL, so DELETE /users/{id} left every
    document behind owned by nobody — with its runs, findings and jobs, which
    cascade from the document and so were never reached. Same for feedback
    votes. audit_log.actor_user_id stays SET NULL on purpose.

    Looks the constraints up by (table, referenced table) instead of trusting
    Postgres' default naming, and rewrites one only when its delete rule is not
    already 'c'; re-running is a no-op.

    Does NOT retro-clean documents orphaned by earlier deletions: user_id IS
    NULL is also a legitimate guest upload, so the two cannot be told apart
    afterwards.
    """
    if pool is None:
        return
    for table in ("documents", "feedback"):
        try:
            async with pool.acquire(timeout=5.0) as conn:
                existing = await conn.fetchval(
                    """
                    SELECT c.conname
                      FROM pg_constraint c
                      JOIN pg_class t ON t.oid = c.conrelid
                      JOIN pg_class r ON r.oid = c.confrelid
                     WHERE t.relname = $1
                       AND r.relname = 'users'
                       AND c.contype = 'f'
                       AND c.confdeltype <> 'c'
                    """,
                    table,
                )
                if existing is None:
                    continue
                async with conn.transaction():
                    await conn.execute(
                        f'ALTER TABLE {table} DROP CONSTRAINT "{existing}"'
                    )
                    await conn.execute(
                        f"ALTER TABLE {table} ADD CONSTRAINT {table}_user_id_fkey "
                        "FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE"
                    )
            logger.info("user-delete-cascade migration applied to %s", table)
        except Exception as e:
            logger.warning("user-delete-cascade migration skipped for %s: %s", table, e)


async def _migrate_feedback_one_vote(pool) -> None:
    """Idempotent: one feedback vote per (finding, user) (migration 015).

    Deletes pre-existing duplicates, keeping each user's most recent vote, so
    the unique index can be built on a database that already has them. Without
    this the admin Feedback tab counted every re-vote as a new data point.
    """
    if pool is None:
        return
    try:
        async with pool.acquire(timeout=5.0) as conn:
            await conn.execute(
                """
                DELETE FROM feedback f
                 WHERE f.finding_id IS NOT NULL
                   AND f.user_id IS NOT NULL
                   AND EXISTS (
                         SELECT 1 FROM feedback k
                          WHERE k.finding_id = f.finding_id
                            AND k.user_id    = f.user_id
                            AND (k.created_at, k.feedback_id) > (f.created_at, f.feedback_id)
                       )
                """
            )
            await conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_feedback_one_vote_per_finding "
                "ON feedback (finding_id, user_id) "
                "WHERE finding_id IS NOT NULL AND user_id IS NOT NULL"
            )
        logger.info("one-vote-per-finding migration applied (idempotent)")
    except Exception as e:
        logger.warning("one-vote-per-finding migration skipped: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan - pool creation and cleanup."""
    # Startup: bootstrap OpenTelemetry (no-op unless OTEL_EXPORTER_OTLP_ENDPOINT
    # is set — see app/core/telemetry/bootstrap.py). All routes are already
    # registered by import time (the app.include_router calls above), so
    # FastAPIInstrumentor sees the full route table here.
    setup_telemetry("inclusify-backend", app)

    # Startup: create asyncpg pool
    try:
        app.state.db_pool = await create_pool()
    except Exception as e:
        logger.error(f"Failed to create database pool: {e}")
        app.state.db_pool = None

    # Startup: apply idempotent feedback schema migration
    await _migrate_feedback_table(app.state.db_pool)

    # Startup: apply idempotent queue-cancel + avatar migrations
    await _migrate_job_cancel_status(app.state.db_pool)
    await _migrate_user_photo(app.state.db_pool)
    await _migrate_dm_read_receipts(app.state.db_pool)
    await _migrate_dm_soft_delete(app.state.db_pool)
    await _migrate_analysis_run_score(app.state.db_pool)
    await _migrate_one_active_job(app.state.db_pool)
    await _migrate_feedback_one_vote(app.state.db_pool)
    await _migrate_user_delete_cascade(app.state.db_pool)
    await _migrate_forum_keyset_indexes(app.state.db_pool)

    # Startup: create SQLAlchemy tables (for FastAPI Users)
    try:
        await create_db_and_tables()
    except Exception as e:
        logger.error(f"Failed to create SQLAlchemy tables: {e}")

    # Startup: ensure blob storage container exists
    await ensure_container()

    # Startup: pre-load Docling model weights so the first upload is not slow.
    #
    # Deliberately NOT awaited. Awaiting it held the lifespan open, and until
    # that returns uvicorn never completes startup and the edge 502s every
    # route, /health included — a throttled Hugging Face Hub raises nothing and
    # simply crawls, which kept a container unreachable for 25 minutes.
    #
    # A timeout is NOT the fix: warm_up_docling hands the work to a thread via
    # run_in_executor, and those are not cancellable (the same trap documented
    # on ingestion/service.py's document_timeout — a reaped job left Tesseract
    # burning cores behind every job that followed). wait_for would return
    # control while the download carried on unsupervised.
    #
    # So it runs as a background task: startup completes immediately and the
    # warm-up lands when it lands. Serving before the warm-up finishes means an
    # upload can now arrive mid-warm-up, which the converter cache alone did NOT
    # make safe — the weights load lazily inside convert(), outside the lock that
    # guards the build. _warm_up_sync holds _init_lock across its convert() so
    # that upload waits for the pipeline instead of racing it; see the note there.
    async def _warm_up_docling_bg() -> None:
        try:
            await warm_up_docling()
        except Exception as e:
            logger.warning("Docling warm-up failed (the first upload will load the weights): %s", e)

    app.state.docling_warmup = asyncio.create_task(_warm_up_docling_bg())

    # Startup: initialize Redis for refresh tokens
    try:
        app.state.redis = await init_redis()
        logger.info("Redis connection established")
    except Exception as e:
        logger.warning(f"Redis connection failed (auth will work without refresh): {e}")
        app.state.redis = None

    yield

    # Shutdown: stop waiting on the warm-up. Cancelling the task does not stop
    # the executor thread underneath it (see above) — this only drops our
    # reference so the loop is not left with a pending task on close.
    warmup = getattr(app.state, "docling_warmup", None)
    if warmup is not None and not warmup.done():
        warmup.cancel()

    # Shutdown: close Redis
    await close_redis()

    # Shutdown: close asyncpg pool
    if app.state.db_pool:
        await app.state.db_pool.close()


app = FastAPI(
    title="Inclusify Backend",
    description="API for checking inclusive language",
    lifespan=lifespan,
)

# CORS configuration (NFR-X2 / AC-A4, T-A3.2).
#
# Per-environment origins via ALLOWED_ORIGINS (comma-separated; see .env.example
# for dev/prod values). Dev default covers the frontend dev server on :3000
# calling the backend directly on :8000 — the dockerized nginx edge on :80
# fronts both frontend and backend as one origin (nginx/nginx.conf), so that
# path is same-origin and never needs CORS at all.
def _resolve_allowed_origins(env_value: str) -> list[str]:
    """Parse ALLOWED_ORIGINS into an explicit origin allowlist.

    Fail-safe invariant (structural, not just documented): allow_credentials
    is always True below, and "*" must never reach CORSMiddleware as an
    origin in that case — the browser would let any site read authenticated
    responses. So "*" is stripped here (loudly) rather than trusted, and an
    unset/empty/wildcard-only env falls back to explicit local dev origins.
    """
    parsed = [o.strip() for o in env_value.split(",") if o.strip()]
    if "*" in parsed:
        logger.warning(
            "ALLOWED_ORIGINS contained '*' — dropping it because "
            "allow_credentials=True can never be combined with a wildcard "
            "origin. Set explicit origins instead."
        )
        parsed = [o for o in parsed if o != "*"]
    return parsed or ["http://localhost:3000", "http://127.0.0.1:3000"]


_allowed_origins = _resolve_allowed_origins(os.getenv("ALLOWED_ORIGINS", ""))

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    # Exactly the verbs the routers use — no "*". PUT is used by the forum
    # reactions endpoint (PUT /forum/reactions/{type}/{id}); without it the
    # cross-origin preflight for like/dislike fails with "Disallowed CORS method".
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    # Exactly what lib/api/client.ts sends — no "*". Content-Type is also
    # CORS-safelisted by default, listed here for clarity.
    allow_headers=["Authorization", "Content-Type"],
    # Cache preflight responses so repeat calls skip the extra OPTIONS round-trip.
    max_age=600,
)


# Security headers on every API response (T-A3.8, raised by the T-A3.1 audit —
# NFR-X1). The API serves JSON only, so nosniff + deny-framing are safe blanket
# defaults. HSTS is deliberately absent: TLS terminates at the cloud ingress
# (Epic D), and local dev is plain HTTP.
@app.middleware("http")
async def _security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


# Health check router (before API prefix)
app.include_router(health_router)

# Auth routers (FastAPI Users)
app.include_router(auth_router, prefix="/auth/jwt", tags=["Auth"])
app.include_router(register_router, prefix="/auth/jwt", tags=["Auth"])
app.include_router(password_reset_router, prefix="/auth/jwt", tags=["Auth"])
app.include_router(users_router, prefix="/users", tags=["Users"])

# Google OAuth router
app.include_router(google_oauth_router, prefix="/auth/google", tags=["Auth"])

# API routers
app.include_router(ingestion_router.router, prefix="/api/v1/ingestion", tags=["Ingestion"])
app.include_router(analysis_router.router, prefix="/api/v1/analysis", tags=["Analysis"])
app.include_router(admin_router.router, prefix="/api/v1/admin", tags=["Admin"])
app.include_router(profile_router.router, prefix="/api/v1/users", tags=["Profile"])
app.include_router(contact_router.router, prefix="/api/v1/contact", tags=["Contact"])
app.include_router(feedback_router.router, prefix="/api/v1/feedback", tags=["Feedback"])
app.include_router(documents_router.router, prefix="/api/v1/documents", tags=["Documents"])
app.include_router(forum_router.router, prefix="/api/v1/forum", tags=["Forum"])


@app.get("/")
async def root():
    return {"message": "Inclusify API is running", "status": "OK"}


@app.get("/api/v1/config")
async def get_config():
    """NFR-X9 capability check: which P2-only features are enabled. UI and API
    both gate on this single source of truth — flag off means the unchanged
    baseline P1 product, flag on is purely additive."""
    return {"queue": settings.FEATURE_QUEUE, "forum": settings.FEATURE_FORUM}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
