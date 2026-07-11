-- 010: queue cancel. Widen analysis_jobs.status to allow 'cancelled' (set by
-- POST /api/v1/documents/{id}/cancel). Applied idempotently at backend startup
-- by _migrate_job_cancel_status() in app/main.py; this file is the canonical record.
ALTER TABLE analysis_jobs DROP CONSTRAINT IF EXISTS analysis_jobs_status_check;
ALTER TABLE analysis_jobs ADD CONSTRAINT analysis_jobs_status_check
  CHECK (status IN ('queued','running','done','failed','cancelled'));
