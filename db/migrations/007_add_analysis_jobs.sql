-- 007: analysis_jobs — the document-queue scheduling table (CONTRACT-JOBS, T-B1.1).
--
-- Scheduling lifecycle, distinct from analysis_runs (the execution record).
-- A job is created at upload (status='queued'); the worker later produces an
-- analysis_runs row and links it via run_id. Redis holds the rebuildable
-- scheduling index (see app/modules/queue/scheduling_index.py); Postgres here
-- is the durable source of truth.

CREATE TABLE IF NOT EXISTS analysis_jobs (
  job_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id     TEXT NOT NULL,                                 -- fairness partition key (WFQ)
  document_id   UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
  doc_length    INT NOT NULL CHECK (doc_length >= 0),          -- SJF key
  urgent        BOOLEAN NOT NULL DEFAULT FALSE,                -- client-set priority tier
  status        TEXT NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued','running','done','failed')),
  run_id        UUID REFERENCES analysis_runs(run_id) ON DELETE SET NULL,  -- set when executed
  error_message TEXT,
  submitted_at  TIMESTAMP NOT NULL DEFAULT NOW(),
  started_at    TIMESTAMP,
  finished_at   TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON analysis_jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_client ON analysis_jobs(client_id, status);
