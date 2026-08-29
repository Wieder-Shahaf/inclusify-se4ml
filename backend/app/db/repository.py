import asyncpg
import json
from typing import Optional


async def get_user_by_email(conn: asyncpg.Connection, email: str):
    return await conn.fetchrow(
        "SELECT user_id, role FROM users WHERE email=$1 LIMIT 1;",
        email,
    )


# Added Optional[str] to explicitly handle guest users (NULL)
async def create_document(
    conn: asyncpg.Connection,
    user_id: Optional[str],
    input_type: str,
    language: str,
    private_mode: bool,
    mime_type: str = "text/plain",
    original_filename: Optional[str] = None,
    text_storage_ref: Optional[str] = None,
    text_sha256: Optional[str] = None,
    title: Optional[str] = None,
    author: Optional[str] = None,
    page_count: Optional[int] = None,
    detected_language: Optional[str] = None,
    file_storage_ref: Optional[str] = None,
):
    row = await conn.fetchrow(
        """
        INSERT INTO documents
          (user_id, input_type, language, private_mode, original_filename, mime_type, text_storage_ref, text_sha256, title, author, page_count, detected_language, file_storage_ref)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
        RETURNING document_id;
        """,
        user_id,
        input_type,
        language,
        private_mode,
        original_filename,
        mime_type,
        text_storage_ref,
        text_sha256,
        title,
        author,
        page_count,
        detected_language,
        file_storage_ref,
    )
    return row["document_id"]


async def set_document_text(
    conn: asyncpg.Connection,
    document_id,
    text_storage_ref: str,
    text_sha256: str,
    detected_language: Optional[str] = None,
    page_count: Optional[int] = None,
):
    """Persist the text a worker extracted from a queued doc's raw file, so
    re-analysis reuses it instead of re-extracting (COALESCE keeps existing
    detected_language/page_count if the worker didn't determine them)."""
    await conn.execute(
        """
        UPDATE documents
        SET text_storage_ref = $2,
            text_sha256 = $3,
            detected_language = COALESCE($4, detected_language),
            page_count = COALESCE($5, page_count)
        WHERE document_id = $1
        """,
        document_id, text_storage_ref, text_sha256, detected_language, page_count,
    )


async def create_run(conn: asyncpg.Connection, document_id, model_version: str, status: str, config_snapshot: dict):
    row = await conn.fetchrow(
        """
        INSERT INTO analysis_runs
          (document_id, status, model_version, config_snapshot, started_at)
        VALUES ($1,$2,$3,$4::jsonb, NOW())
        RETURNING run_id;
        """,
        document_id,
        status,
        model_version,
        json.dumps(config_snapshot, ensure_ascii=False),
    )
    return row["run_id"]


async def create_job(
    conn: asyncpg.Connection,
    client_id: str,
    document_id,
    doc_length: int,
    urgent: bool = False,
):
    """Create a queued analysis_jobs row (CONTRACT-JOBS). Returns job_id.

    status defaults to 'queued' and submitted_at to NOW() in the schema.
    """
    row = await conn.fetchrow(
        """
        INSERT INTO analysis_jobs (client_id, document_id, doc_length, urgent)
        VALUES ($1,$2,$3,$4)
        RETURNING job_id;
        """,
        client_id,
        document_id,
        doc_length,
        urgent,
    )
    return row["job_id"]


async def get_job(conn: asyncpg.Connection, job_id):
    """Fetch a single analysis_jobs row (or None)."""
    return await conn.fetchrow("SELECT * FROM analysis_jobs WHERE job_id = $1", job_id)


async def list_queued_jobs(conn: asyncpg.Connection, client_id: str):
    """Queued jobs for a client with their wait age — feeds the scheduler (T-B2.2)."""
    return await conn.fetch(
        """
        SELECT job_id, urgent, doc_length,
               EXTRACT(EPOCH FROM (NOW() - submitted_at)) AS age_seconds
        FROM analysis_jobs
        WHERE client_id = $1 AND status = 'queued'
        """,
        client_id,
    )


async def get_document(conn: asyncpg.Connection, document_id):
    """Fetch a single documents row (or None)."""
    return await conn.fetchrow("SELECT * FROM documents WHERE document_id = $1", document_id)


async def get_active_job_for_document(conn: asyncpg.Connection, document_id):
    """Most recent still-cancellable job (queued or running) for a document, or None."""
    return await conn.fetchrow(
        """
        SELECT * FROM analysis_jobs
        WHERE document_id = $1 AND status IN ('queued','running')
        ORDER BY submitted_at DESC
        LIMIT 1
        """,
        document_id,
    )


async def set_user_photo(conn: asyncpg.Connection, user_id, photo_url: Optional[str]) -> bool:
    """Set (or clear, with NULL) a user's avatar URL. Returns True if a row matched."""
    result = await conn.execute(
        "UPDATE users SET photo_url = $2, updated_at = NOW() WHERE user_id = $1",
        user_id,
        photo_url,
    )
    return result == "UPDATE 1"


async def set_job_status(conn: asyncpg.Connection, job_id, status: str, error_message: str = None, run_id=None):
    """Transition a job's queue status, stamping started_at/finished_at as it
    moves, and linking the produced run when given (run_id)."""
    await conn.execute(
        """
        UPDATE analysis_jobs
        SET status = $2,
            started_at  = CASE WHEN $2 = 'running'                        THEN NOW() ELSE started_at END,
            finished_at = CASE WHEN $2 IN ('done','failed','cancelled')   THEN NOW() ELSE finished_at END,
            error_message = COALESCE($3, error_message),
            run_id = COALESCE($4, run_id)
        WHERE job_id = $1
        """,
        job_id,
        status,
        error_message,
        run_id,
    )


async def purge_cancelled(conn: asyncpg.Connection, older_than_hours: int = 24) -> tuple[int, list[str]]:
    """Hard-delete documents whose LATEST job is 'cancelled' and was cancelled
    more than ``older_than_hours`` ago and that were never successfully analyzed.

    Cancelling keeps the document around (so the user can Resume); this reclaims
    it once the grace window passes. ON DELETE CASCADE on documents removes the
    doc's jobs/runs/findings/suggestions. The NOT EXISTS(succeeded) guard means
    a document with a prior good analysis is never destroyed.

    Returns ``(num_documents_deleted, orphaned_blob_refs)``. Blobs are
    content-addressed (identical text ⇒ shared ref), so a ref is reported for
    deletion ONLY when no surviving document still references it — the caller
    then removes those blobs (repo stays DB-only; storage I/O lives in the cron).
    """
    rows = await conn.fetch(
        """
        WITH latest AS (
            SELECT DISTINCT ON (document_id) document_id, status, finished_at
            FROM analysis_jobs
            ORDER BY document_id, submitted_at DESC
        ),
        deleted AS (
            DELETE FROM documents d
            USING latest l
            WHERE d.document_id = l.document_id
              AND l.status = 'cancelled'
              AND l.finished_at < NOW() - make_interval(hours => $1)
              AND NOT EXISTS (
                  SELECT 1 FROM analysis_runs r
                  WHERE r.document_id = d.document_id AND r.status = 'succeeded'
              )
            RETURNING d.text_storage_ref, d.file_storage_ref
        )
        SELECT text_storage_ref, file_storage_ref FROM deleted
        """,
        older_than_hours,
    )
    count = len(rows)

    candidate_refs: set[str] = set()
    for r in rows:
        for ref in (r["text_storage_ref"], r["file_storage_ref"]):
            if ref:
                candidate_refs.add(ref)

    orphaned: list[str] = []
    for ref in candidate_refs:
        still_used = await conn.fetchval(
            "SELECT 1 FROM documents WHERE text_storage_ref = $1 OR file_storage_ref = $1 LIMIT 1",
            ref,
        )
        if not still_used:
            orphaned.append(ref)
    return count, orphaned


async def delete_run(conn: asyncpg.Connection, run_id) -> None:
    """Hard-delete an analysis run + its findings/suggestions (ON DELETE CASCADE).
    Used to discard the result of a job cancelled while it was already running;
    analysis_jobs.run_id is set NULL (its own ON DELETE SET NULL)."""
    await conn.execute("DELETE FROM analysis_runs WHERE run_id = $1", run_id)


async def delete_document(conn: asyncpg.Connection, document_id) -> list[str]:
    """Hard-delete a document (cascade: jobs/runs/findings/suggestions) and return
    the blob refs no surviving document still references (blobs are
    content-addressed, so a ref shared by another doc is kept). Caller deletes
    those blobs. Mirrors purge_cancelled, for an immediate single-doc delete."""
    rows = await conn.fetch(
        "DELETE FROM documents WHERE document_id = $1 RETURNING text_storage_ref, file_storage_ref",
        document_id,
    )
    candidate_refs: set[str] = set()
    for r in rows:
        for ref in (r["text_storage_ref"], r["file_storage_ref"]):
            if ref:
                candidate_refs.add(ref)
    orphaned: list[str] = []
    for ref in candidate_refs:
        still_used = await conn.fetchval(
            "SELECT 1 FROM documents WHERE text_storage_ref = $1 OR file_storage_ref = $1 LIMIT 1",
            ref,
        )
        if not still_used:
            orphaned.append(ref)
    return orphaned


async def blob_refs_owned_only_by_user(conn: asyncpg.Connection, user_id) -> list[str]:
    """Blob refs that would be left dangling by deleting ``user_id``.

    Call this BEFORE the delete: once the user row is gone the documents have
    cascaded away with it and the refs are unrecoverable. Storage cannot be
    reached by a foreign key, so this is the only thing standing between a
    deleted account and its files living on in blob storage forever.

    Blobs are content-addressed (identical bytes => shared ref), so a ref is
    returned ONLY when no document outside this user's own still references it.
    Same contract as delete_document/purge_cancelled: repo stays DB-only, the
    caller does the storage I/O.
    """
    rows = await conn.fetch(
        "SELECT text_storage_ref, file_storage_ref FROM documents WHERE user_id = $1",
        user_id,
    )
    candidate_refs: set[str] = set()
    for r in rows:
        for ref in (r["text_storage_ref"], r["file_storage_ref"]):
            if ref:
                candidate_refs.add(ref)

    orphaned: list[str] = []
    for ref in candidate_refs:
        shared = await conn.fetchval(
            """
            SELECT 1 FROM documents
             WHERE (text_storage_ref = $1 OR file_storage_ref = $1)
               AND user_id IS DISTINCT FROM $2
             LIMIT 1
            """,
            ref,
            user_id,
        )
        if not shared:
            orphaned.append(ref)
    return orphaned


#  Added error_message parameter to handle 'failed' runs
async def finish_run(
    conn: asyncpg.Connection,
    run_id,
    status: str,
    runtime_ms: int,
    error_message: Optional[str] = None,
    score: Optional[float] = None,
):
    await conn.execute(
        """
        UPDATE analysis_runs
        SET status=$1, finished_at=NOW(), runtime_ms=$2, error_message=$3, score=$4
        WHERE run_id=$5;
        """,
        status,
        runtime_ms,
        error_message,
        score,
        run_id,
    )


async def insert_finding(
    conn: asyncpg.Connection,
    run_id,
    category: str,
    severity: str,
    start_idx: int,
    end_idx: int,
    explanation: Optional[str] = None,
    excerpt_redacted: Optional[str] = None,
    confidence=None,
):
    row = await conn.fetchrow(
        """
        INSERT INTO findings
          (run_id, category, severity, start_idx, end_idx, confidence, explanation, excerpt_redacted)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
        RETURNING finding_id;
        """,
        run_id,
        category,
        severity,
        start_idx,
        end_idx,
        confidence,
        explanation,
        excerpt_redacted,
    )
    return row["finding_id"]


async def get_or_create_guideline_source(
    conn: asyncpg.Connection,
    name: str,
    publisher: Optional[str] = None,
    url: Optional[str] = None,
):
    """Resolve a citation to a guideline_sources row, creating it if missing.

    Returns source_id. No unique constraint on (name, url) exists, so this is
    SELECT-then-INSERT; a concurrent duplicate row is harmless (both link fine).
    """
    row = await conn.fetchrow(
        "SELECT source_id FROM guideline_sources WHERE name = $1 AND url IS NOT DISTINCT FROM $2 LIMIT 1;",
        name,
        url,
    )
    if row:
        return row["source_id"]
    row = await conn.fetchrow(
        """
        INSERT INTO guideline_sources (name, publisher, url)
        VALUES ($1,$2,$3)
        RETURNING source_id;
        """,
        name,
        publisher,
        url,
    )
    return row["source_id"]


async def insert_suggestion(
    conn: asyncpg.Connection,
    finding_id,
    language: str,
    replacement_text: str,
    rationale: Optional[str] = None,
    source_id=None,
):
    await conn.execute(
        """
        INSERT INTO suggestions
          (finding_id, language, replacement_text, rationale, source_id)
        VALUES ($1,$2,$3,$4,$5);
        """,
        finding_id,
        language,
        replacement_text,
        rationale,
        source_id,
    )


async def get_user_history(
    conn: asyncpg.Connection,
    user_id,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    rows = await conn.fetch(
        """
        SELECT
            ar.run_id,
            ar.started_at,
            ar.finished_at,
            ar.runtime_ms,
            ar.score,
            d.document_id,
            d.original_filename,
            d.title,
            d.input_type,
            d.language,
            d.detected_language,
            d.page_count,
            COUNT(f.finding_id)                                       AS findings_count,
            COUNT(CASE WHEN f.severity = 'low'    THEN 1 END)        AS findings_low,
            COUNT(CASE WHEN f.severity = 'medium' THEN 1 END)        AS findings_medium,
            COUNT(CASE WHEN f.severity = 'high'   THEN 1 END)        AS findings_high
        FROM analysis_runs ar
        JOIN documents d ON ar.document_id = d.document_id
        LEFT JOIN findings f ON f.run_id = ar.run_id
        WHERE d.user_id = $1
          AND ar.status = 'succeeded'
          AND d.deleted_at IS NULL
        GROUP BY ar.run_id, ar.started_at, ar.finished_at, ar.runtime_ms, ar.score,
                 d.document_id, d.original_filename, d.title, d.input_type,
                 d.language, d.detected_language, d.page_count
        ORDER BY ar.started_at DESC
        LIMIT $2 OFFSET $3
        """,
        user_id,
        limit,
        offset,
    )
    return [dict(r) for r in rows]


async def get_user_history_kpis(
    conn: asyncpg.Connection,
    user_id,
) -> dict:
    row = await conn.fetchrow(
        """
        SELECT
            COUNT(DISTINCT ar.run_id)                                  AS total_analyses,
            COUNT(f.finding_id)                                        AS total_findings,
            COUNT(CASE WHEN f.severity = 'low'    THEN 1 END)         AS findings_low,
            COUNT(CASE WHEN f.severity = 'medium' THEN 1 END)         AS findings_medium,
            COUNT(CASE WHEN f.severity = 'high'   THEN 1 END)         AS findings_high
        FROM analysis_runs ar
        JOIN documents d ON ar.document_id = d.document_id
        LEFT JOIN findings f ON f.run_id = ar.run_id
        WHERE d.user_id = $1
          AND ar.status = 'succeeded'
          AND d.deleted_at IS NULL
        """,
        user_id,
    )
    if row:
        return dict(row)
    return {"total_analyses": 0, "total_findings": 0, "findings_low": 0, "findings_medium": 0, "findings_high": 0}


async def get_run_details(conn: asyncpg.Connection, run_id, user_id) -> Optional[dict]:
    row = await conn.fetchrow(
        """
        SELECT ar.run_id, ar.started_at, ar.finished_at, ar.runtime_ms, ar.status, ar.score,
               d.document_id, d.original_filename, d.title, d.input_type,
               d.language, d.detected_language, d.page_count, d.text_storage_ref
        FROM analysis_runs ar
        JOIN documents d ON ar.document_id = d.document_id
        WHERE ar.run_id = $1 AND d.user_id = $2 AND d.deleted_at IS NULL
        """,
        run_id,
        user_id,
    )
    if not row:
        return None
    findings = await conn.fetch(
        """
        SELECT f.finding_id, f.category, f.severity, f.start_idx, f.end_idx,
               f.confidence, f.explanation, f.excerpt_redacted,
               s.replacement_text,
               gs.name AS source_name, gs.url AS source_url,
               fb.vote AS my_vote
        FROM findings f
        LEFT JOIN suggestions s ON s.finding_id = f.finding_id
        LEFT JOIN guideline_sources gs ON gs.source_id = s.source_id
        -- The caller's own vote, so re-opening an analysis shows what they
        -- already said instead of offering a fresh vote. At most one row:
        -- uq_feedback_one_vote_per_finding (migration 015) makes
        -- (finding_id, user_id) unique, so this cannot fan out the result.
        LEFT JOIN feedback fb
               ON fb.finding_id = f.finding_id AND fb.user_id = $2
        WHERE f.run_id = $1
        ORDER BY f.start_idx
        """,
        run_id,
        user_id,
    )
    result = dict(row)
    result["findings"] = [dict(f) for f in findings]
    return result


async def run_owned_by_user(conn: asyncpg.Connection, run_id, user_id) -> bool:
    """Lightweight ownership check (no findings fetch) for per-run resources."""
    return bool(
        await conn.fetchval(
            """
            SELECT 1
            FROM analysis_runs ar
            JOIN documents d ON ar.document_id = d.document_id
            WHERE ar.run_id = $1 AND d.user_id = $2 AND d.deleted_at IS NULL
            """,
            run_id,
            user_id,
        )
    )


async def feedback_target_owned_by_user(conn: asyncpg.Connection, run_id, finding_id, user_id) -> bool:
    """True when the caller owns the run a vote is being attached to.

    Also requires finding_id (when given) to belong to that same run, so a
    finding from someone else's analysis cannot be smuggled in alongside an
    owned run_id.
    """
    if run_id is None:
        return False
    if not await run_owned_by_user(conn, run_id, user_id):
        return False
    if finding_id is None:
        return True
    return bool(
        await conn.fetchval(
            "SELECT 1 FROM findings WHERE finding_id = $1 AND run_id = $2",
            finding_id,
            run_id,
        )
    )


async def soft_delete_document_by_run(conn: asyncpg.Connection, run_id, user_id) -> bool:
    """Soft-delete the DOCUMENT the given run belongs to, hiding all of its runs.

    Named for what it does. The old name (soft_delete_run) read as a per-run
    delete, but the statement stamps documents.deleted_at, and the history query
    filters on that -- so deleting one run of a re-analysed document hid every
    run of it. That is the behaviour the UI wants (the history page renders one
    row per document, not per run: frontend/app/[locale]/history/page.tsx), so
    the fix is the name and this note, not the SQL.
    """
    result = await conn.execute(
        """
        UPDATE documents SET deleted_at = NOW()
        WHERE document_id = (
            SELECT document_id FROM analysis_runs WHERE run_id = $1
        ) AND user_id = $2 AND deleted_at IS NULL
        """,
        run_id,
        user_id,
    )
    return result == "UPDATE 1"


async def insert_feedback(
    conn: asyncpg.Connection,
    feedback_type: str,
    vote: str,
    run_id=None,
    finding_id=None,
    user_id=None,
    flagged_text: Optional[str] = None,
    severity: Optional[str] = None,
    start_idx: Optional[int] = None,
    end_idx: Optional[int] = None,
    comment: Optional[str] = None,
) -> str:
    row = await conn.fetchrow(
        """
        INSERT INTO feedback
          (run_id, finding_id, user_id, feedback_type, vote,
           flagged_text, severity, start_idx, end_idx, comment)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
        -- One vote per (finding, user): a repeat vote REPLACES the previous
        -- one instead of adding a row, so re-opening an analysis and voting
        -- again is a change of opinion, not a second data point inflating the
        -- admin totals. Matches the partial index from migration 015, so the
        -- conflict target repeats its predicate. Guest / unattributed votes
        -- (either column NULL) fall outside the index and still plain-insert.
        ON CONFLICT (finding_id, user_id)
          WHERE finding_id IS NOT NULL AND user_id IS NOT NULL
        DO UPDATE SET
          vote          = EXCLUDED.vote,
          feedback_type = EXCLUDED.feedback_type,
          run_id        = EXCLUDED.run_id,
          flagged_text  = EXCLUDED.flagged_text,
          severity      = EXCLUDED.severity,
          start_idx     = EXCLUDED.start_idx,
          end_idx       = EXCLUDED.end_idx,
          -- keep an earlier written comment when the new vote carries none
          comment       = COALESCE(EXCLUDED.comment, feedback.comment),
          created_at    = NOW()
        RETURNING feedback_id;
        """,
        run_id,
        finding_id,
        user_id,
        feedback_type,
        vote,
        flagged_text,
        severity,
        start_idx,
        end_idx,
        comment,
    )
    return row["feedback_id"]


async def insert_model_metric(conn: asyncpg.Connection, data: dict) -> None:
    """Insert one row of per-request vLLM inference metrics.

    Args:
        conn: asyncpg connection (caller manages transaction if needed).
        data: Dict produced by CallMetrics.to_insert_dict().
    """
    await conn.execute(
        """
        INSERT INTO model_metrics (
            analysis_mode,
            total_sentences,
            llm_calls,
            llm_successes,
            llm_errors,
            llm_timeouts,
            circuit_breaker_trips,
            avg_latency_ms,
            min_latency_ms,
            max_latency_ms,
            total_runtime_ms
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11);
        """,
        data["analysis_mode"],
        data["total_sentences"],
        data["llm_calls"],
        data["llm_successes"],
        data["llm_errors"],
        data["llm_timeouts"],
        data["circuit_breaker_trips"],
        data["avg_latency_ms"],
        data["min_latency_ms"],
        data["max_latency_ms"],
        data["total_runtime_ms"],
    )
