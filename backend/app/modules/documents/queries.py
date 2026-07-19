"""Raw SQL queries for the personal-area document listing (T-A2.2, T-B1.2).

Mirrors the query shape of app/db/repository.py's get_user_history() —
same multi-step (documents, then their runs, then their queue jobs) pattern,
scoped to one user.
"""
import asyncpg


async def get_user_documents(conn: asyncpg.Connection, user_id) -> list[dict]:
    """The caller's own documents (not soft-deleted), each with its analysis
    runs (reports) and latest queue job status.

    STRICT ownership: always filtered by user_id server-side — callers must
    never pass a client-supplied id here (AC-A2).

    ponytail: no pagination yet — LIMIT 200 is a safety cap, not a page size.
    Add limit/offset like get_user_history() if a user's list actually grows
    past that.
    """
    doc_rows = await conn.fetch(
        """
        SELECT document_id, original_filename, title, input_type, language,
               detected_language, page_count, created_at
        FROM documents
        WHERE user_id = $1 AND deleted_at IS NULL
        ORDER BY created_at DESC
        LIMIT 200
        """,
        user_id,
    )
    if not doc_rows:
        return []

    doc_ids = [r["document_id"] for r in doc_rows]
    run_rows = await conn.fetch(
        """
        SELECT ar.run_id, ar.document_id, ar.status, ar.started_at, ar.finished_at,
               COUNT(f.finding_id) AS findings_count
        FROM analysis_runs ar
        LEFT JOIN findings f ON f.run_id = ar.run_id
        WHERE ar.document_id = ANY($1::uuid[])
        GROUP BY ar.run_id, ar.document_id, ar.status, ar.started_at, ar.finished_at
        ORDER BY ar.started_at DESC
        """,
        doc_ids,
    )

    # T-B1.2: each document's latest analysis_jobs row (queued|running|done|failed) —
    # DISTINCT ON picks one row per document, the most recently submitted job.
    job_rows = await conn.fetch(
        """
        SELECT DISTINCT ON (document_id) document_id, status, error_message
        FROM analysis_jobs
        WHERE document_id = ANY($1::uuid[])
        ORDER BY document_id, submitted_at DESC
        """,
        doc_ids,
    )

    reports_by_doc: dict = {}
    for r in run_rows:
        reports_by_doc.setdefault(r["document_id"], []).append(dict(r))

    job_status_by_doc = {r["document_id"]: r["status"] for r in job_rows}
    job_error_by_doc = {r["document_id"]: r["error_message"] for r in job_rows}

    return [
        {
            **dict(d),
            "reports": reports_by_doc.get(d["document_id"], []),
            "job_status": job_status_by_doc.get(d["document_id"]),
            "job_error": job_error_by_doc.get(d["document_id"]),
        }
        for d in doc_rows
    ]
