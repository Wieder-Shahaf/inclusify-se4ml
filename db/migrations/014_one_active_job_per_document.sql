-- 014: at most one queued/running analysis_jobs row per document.
--
-- Four concurrent POST /api/v1/documents/{id}/reanalyze calls (a double-clicked
-- button) each returned 200 and each created a job: one user action bought four
-- model workloads and left the document with five runs. A check-then-insert in
-- the handler cannot close that on its own, so the guarantee lives here and the
-- handler translates the violation into 409.
--
-- Applied idempotently at backend startup by _migrate_one_active_job() in
-- app/main.py; this file is the canonical record.

-- Collapse any duplicates that predate the index, keeping the newest, so the
-- CREATE UNIQUE INDEX below can succeed on an existing database.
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
       );

CREATE UNIQUE INDEX IF NOT EXISTS uq_active_job_per_document
  ON analysis_jobs (document_id)
  WHERE status IN ('queued', 'running');
