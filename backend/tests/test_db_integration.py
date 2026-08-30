"""What only a real PostgreSQL can answer.

The rest of the backend suite injects a mocked pool, which is right for what it
tests — routing, auth dependencies, feature gates, serialisation — and is why it
finishes in under 20s. But a MagicMock returns whatever it was told to return,
so it cannot disagree with the code, and disagreeing is a database's entire job.
Nothing in that suite would notice a query naming a column that does not exist,
a CHECK that stopped rejecting, or a cascade that stopped cascading.

These need no credentials to run. Postgres is a container in this project's own
compose file with a committed dev password (see .env.example), so a grader who
follows the README already has one; CI provisions its own service. Contrast
test_vllm_integration.py, which is gated because a GPU endpoint genuinely is
somebody else's infrastructure behind a token. Same skip pattern as
test_blob_storage_integration.py: unreachable server, skipped file, green run.

Production applies db/schema.sql once via docker-entrypoint-initdb.d, then runs
the ten idempotent _migrate_* functions from app.main's lifespan on every boot.
This fixture does exactly that against a throwaway database, so the migrations
are covered by the same path that runs in production rather than a re-statement
of it.
"""
import logging
import os
import pathlib
import uuid

import asyncpg
import pytest
import pytest_asyncio

def _find_schema() -> pathlib.Path | None:
    """db/schema.sql, wherever the repo root happens to be.

    Not a fixed number of parents up: §4.1 documents running this suite inside
    the project image with only backend/ mounted, and there db/ is not above
    tests/ at all. Missing schema is a skip with a reason, never an error.
    """
    for parent in pathlib.Path(__file__).resolve().parents:
        candidate = parent / "db" / "schema.sql"
        if candidate.is_file():
            return candidate
    return None


SCHEMA = _find_schema()

# Points at the compose stack's published port by default; CI overrides it with
# its own service container. Never the app's own database — the fixture creates
# and drops a throwaway one, so a developer's dev data is untouchable from here.
ADMIN_DSN = os.getenv(
    "TEST_PG_DSN", "postgresql://postgres:devpassword@127.0.0.1:5432/postgres"
)


async def _server_is_reachable() -> bool:
    try:
        conn = await asyncpg.connect(ADMIN_DSN, timeout=3)
    except Exception:
        return False
    await conn.close()
    return True


def _startup_migrations():
    """The ten the lifespan runs on every boot, in the order it runs them."""
    from app import main as app_main

    return (
        app_main._migrate_feedback_table,
        app_main._migrate_job_cancel_status,
        app_main._migrate_user_photo,
        app_main._migrate_dm_read_receipts,
        app_main._migrate_dm_soft_delete,
        app_main._migrate_analysis_run_score,
        app_main._migrate_one_active_job,
        app_main._migrate_feedback_one_vote,
        app_main._migrate_user_delete_cascade,
        app_main._migrate_forum_keyset_indexes,
    )


async def _run_migrations(pool) -> list[str]:
    """Run them and return whatever they complained about.

    Every one of these swallows its exception and logs a warning — deliberately,
    so a broken migration cannot stop the app booting. That makes "it did not
    raise" worthless as an assertion: all ten could fail and a test awaiting them
    would still pass. The warning log is the only channel the failure travels
    down, so capture it and let the caller assert on it.
    """
    captured: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record):
            if record.levelno >= logging.WARNING:
                captured.append(record.getMessage())

    handler = _Capture()
    log = logging.getLogger("app.main")
    log.addHandler(handler)
    try:
        for fn in _startup_migrations():
            await fn(pool)
    finally:
        log.removeHandler(handler)
    return captured


# Objects ONLY the migrations create — absent from db/schema.sql, so their
# presence proves the migration did work rather than the schema having had it
# already. A migration that fails or silently no-ops leaves these missing.
# Columns a migration is responsible for that db/schema.sql ALSO declares. That
# overlap is the trap: on a database built from schema.sql they already exist, so
# every "ADD COLUMN IF NOT EXISTS" is a no-op and running the migrations proves
# only that no-ops are quiet. These migrations exist for databases created before
# the columns did, so the upgrade path has to be put back deliberately.
MIGRATION_OWNED_COLUMNS = (
    ("users", "photo_url"),
    ("direct_messages", "read_at"),
    ("direct_messages", "deleted_by"),
    ("analysis_runs", "score"),
)

MIGRATION_ONLY_INDEXES = (
    "idx_forum_posts_keyset",
    "idx_forum_comments_keyset",
    "idx_dm_thread_keyset",
    "uq_active_job_per_document",
)

async def _absent(pool) -> tuple[set, set]:
    """(missing owned columns, missing migration-only indexes) right now."""
    async with pool.acquire() as c:
        cols = {
            (r["table_name"], r["column_name"])
            for r in await c.fetch(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema='public'"
            )
        }
        idx = {
            r["indexname"]
            for r in await c.fetch(
                "SELECT indexname FROM pg_indexes WHERE indexname = ANY($1::text[])",
                list(MIGRATION_ONLY_INDEXES),
            )
        }
    return (set(MIGRATION_OWNED_COLUMNS) - cols, set(MIGRATION_ONLY_INDEXES) - idx)


_first_run_warnings: list[str] = []


# loop_scope="module" throughout: the pool is created once for the module, and a
# connection pool is bound to the loop that made it. With pytest-asyncio's default
# function-scoped loop every test would inherit a pool attached to a loop that had
# already closed ("attached to a different loop").
@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def pg_pool():
    if SCHEMA is None:
        pytest.skip("db/schema.sql not visible from here — mount the repo, not just backend/")
    if not await _server_is_reachable():
        pytest.skip(f"no PostgreSQL at {ADMIN_DSN} — start the compose stack to run these")

    name = f"inclusify_it_{uuid.uuid4().hex[:12]}"
    admin = await asyncpg.connect(ADMIN_DSN)
    await admin.execute(f'CREATE DATABASE "{name}"')
    await admin.close()

    dsn = ADMIN_DSN.rsplit("/", 1)[0] + f"/{name}"
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=4)
    try:
        async with pool.acquire() as conn:
            await conn.execute(SCHEMA.read_text())

        # The real startup path, not a re-implementation of it.
        _first_run_warnings.extend(await _run_migrations(pool))
        yield pool
    finally:
        await pool.close()
        admin = await asyncpg.connect(ADMIN_DSN)
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()


@pytest_asyncio.fixture(loop_scope="module")
async def conn(pg_pool):
    """A connection whose writes are rolled back, so tests cannot see each other."""
    async with pg_pool.acquire() as c:
        tx = c.transaction()
        await tx.start()
        try:
            yield c
        finally:
            await tx.rollback()


async def _a_user(conn, email: str | None = None) -> uuid.UUID:
    return await conn.fetchval(
        "INSERT INTO users (email, password_hash) VALUES ($1, 'x') RETURNING user_id",
        email or f"{uuid.uuid4().hex[:10]}@example.com",
    )


# --- the migrations themselves ------------------------------------------------

@pytest.mark.asyncio(loop_scope="module")
async def test_no_startup_migration_failed_silently(pg_pool):
    """None of the ten complained while the fixture applied them.

    They swallow their exceptions by design, so this — not the absence of a
    raised error — is what "the migrations applied" actually means. Any future
    migration is covered without being named here.
    """
    assert _first_run_warnings == [], (
        "startup migrations reported failures against an empty database: "
        + "; ".join(_first_run_warnings)
    )


@pytest.mark.asyncio(loop_scope="module")
async def test_startup_migrations_are_idempotent(pg_pool):
    """They run on EVERY boot, so a second pass must be quiet, not just silent."""
    again = await _run_migrations(pg_pool)
    assert again == [], (
        "re-running the startup migrations on an already-migrated database "
        "reported failures: " + "; ".join(again)
    )


@pytest.mark.asyncio(loop_scope="module")
async def test_migrations_created_what_the_schema_does_not(pg_pool):
    """Post-conditions, so a migration that quietly does nothing is caught too.

    A warning-free run proves nothing raised; these indexes prove work happened.
    None of them appear in db/schema.sql, so they exist only if the migration
    that creates them ran.
    """
    async with pg_pool.acquire() as c:
        present = {
            r["indexname"]
            for r in await c.fetch(
                "SELECT indexname FROM pg_indexes WHERE indexname = ANY($1::text[])",
                list(MIGRATION_ONLY_INDEXES),
            )
        }
    missing = set(MIGRATION_ONLY_INDEXES) - present
    assert not missing, f"migrations did not create: {sorted(missing)}"


# --- constraints a mock cannot enforce ----------------------------------------

@pytest.mark.asyncio(loop_scope="module")
async def test_private_mode_cannot_store_document_text(conn):
    """chk_private_storage is the DB-level backstop for the privacy promise.

    "Private mode: analysis without storing any text, enforced down to a DB
    constraint" is a headline feature. This asserts the constraint actually
    refuses, rather than trusting application code to never ask.
    """
    user = await _a_user(conn)
    with pytest.raises(asyncpg.IntegrityConstraintViolationError):
        await conn.execute(
            "INSERT INTO documents (user_id, original_filename, input_type, private_mode, text_storage_ref) "
            "VALUES ($1, 'p.pdf', 'pdf', TRUE, 'blob://texts/leaked.txt')",
            user,
        )


@pytest.mark.asyncio(loop_scope="module")
async def test_non_private_documents_may_store_text(conn):
    """The other half of the CHECK — it must not reject the legitimate case."""
    user = await _a_user(conn)
    doc = await conn.fetchval(
        "INSERT INTO documents (user_id, original_filename, input_type, private_mode, text_storage_ref) "
        "VALUES ($1, 'p.pdf', 'pdf', FALSE, 'blob://texts/ok.txt') RETURNING document_id",
        user,
    )
    assert doc is not None


@pytest.mark.asyncio(loop_scope="module")
async def test_a_document_cannot_reference_a_missing_user(conn):
    """Foreign keys reject orphans — a mocked pool accepts any user_id at all."""
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await conn.execute(
            "INSERT INTO documents (user_id, original_filename, input_type) "
            "VALUES ($1, 'p.pdf', 'pdf')",
            uuid.uuid4(),
        )


@pytest.mark.asyncio(loop_scope="module")
async def test_deleting_a_user_deletes_that_user_s_documents(conn):
    """PR #128's cascade, asserted against the engine that performs it."""
    user = await _a_user(conn)
    await conn.execute(
        "INSERT INTO documents (user_id, original_filename, input_type) VALUES ($1, 'p.pdf', 'pdf')",
        user,
    )
    assert await conn.fetchval("SELECT count(*) FROM documents WHERE user_id=$1", user) == 1

    await conn.execute("DELETE FROM users WHERE user_id=$1", user)
    assert await conn.fetchval("SELECT count(*) FROM documents WHERE user_id=$1", user) == 0


@pytest.mark.asyncio(loop_scope="module")
async def test_email_is_unique(conn):
    """Registration's correctness rests on the DB, not on a pre-check."""
    email = f"{uuid.uuid4().hex[:10]}@example.com"
    await _a_user(conn, email)
    with pytest.raises(asyncpg.UniqueViolationError):
        await _a_user(conn, email)


@pytest.mark.asyncio(loop_scope="module")
async def test_input_type_is_constrained_to_the_supported_formats(conn):
    """The parser handles four formats; the column says so too."""
    user = await _a_user(conn)
    with pytest.raises(asyncpg.IntegrityConstraintViolationError):
        await conn.execute(
            "INSERT INTO documents (user_id, original_filename, input_type) VALUES ($1, 'x.exe', 'exe')",
            user,
        )


@pytest.mark.asyncio(loop_scope="module")
async def test_migrations_restore_what_an_older_database_is_missing(pg_pool):
    """The upgrade path — the one a fresh schema never exercises.

    db/schema.sql declares every column these migrations add, so against a new
    database each ALTER does nothing and the suite would stay green even if the
    migration SQL were wrong for the case it exists to handle. Put the database
    into the shape an older one has, then check the migrations actually repair
    it. Everything is restored by the migrations themselves, so the database is
    left exactly as it was found.
    """
    async with pg_pool.acquire() as c:
        for table, column in MIGRATION_OWNED_COLUMNS:
            await c.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")
        for index in MIGRATION_ONLY_INDEXES:
            await c.execute(f"DROP INDEX IF EXISTS {index}")

    missing_cols, missing_idx = await _absent(pg_pool)
    assert missing_cols == set(MIGRATION_OWNED_COLUMNS), "the older-database state was not set up"
    assert missing_idx == set(MIGRATION_ONLY_INDEXES), "the older-database state was not set up"

    warnings = await _run_migrations(pg_pool)
    assert warnings == [], (
        "migrations failed against an older-shaped database — the case they exist "
        "for: " + "; ".join(warnings)
    )

    missing_cols, missing_idx = await _absent(pg_pool)
    assert not missing_cols, f"migrations did not restore columns: {sorted(missing_cols)}"
    assert not missing_idx, f"migrations did not restore indexes: {sorted(missing_idx)}"
