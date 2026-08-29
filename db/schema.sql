BEGIN;

-- UUID בלי uuid-ossp (יותר יציב לרוב)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1) Users
CREATE TABLE users (
  user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  email TEXT UNIQUE NOT NULL,
  password_hash TEXT,
  sso_provider TEXT,

  role TEXT NOT NULL DEFAULT 'user'
    CHECK (role IN ('user','site_admin')),

  -- FastAPI Users required fields
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  is_superuser BOOLEAN NOT NULL DEFAULT FALSE,
  is_verified BOOLEAN NOT NULL DEFAULT FALSE,

  full_name TEXT,
  profession TEXT,
  institution TEXT,
  photo_url TEXT,

  locale TEXT DEFAULT 'he',
  consent_store_text BOOLEAN NOT NULL DEFAULT FALSE,

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
  last_login_at TIMESTAMP
);

-- 2b) OAuth Accounts (FastAPI Users)
CREATE TABLE oauth_accounts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
  oauth_name TEXT NOT NULL,
  access_token TEXT NOT NULL DEFAULT '',
  expires_at INT,
  refresh_token TEXT,
  account_id TEXT NOT NULL,
  account_email TEXT NOT NULL
);

CREATE INDEX idx_oauth_user ON oauth_accounts(user_id);

-- 3) Documents
CREATE TABLE documents (
  document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  -- CASCADE, not SET NULL: SET NULL kept the document (and its runs, findings
  -- and stored text) alive after the owner was deleted, owned by nobody and
  -- reachable from no personal area — deleting an account left its analyses in
  -- the database. Blobs cannot be reached by a foreign key at all; the account
  -- delete path removes those (see UserManager.on_before_delete).
  user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,

  input_type TEXT NOT NULL CHECK (input_type IN ('pdf', 'docx', 'pptx', 'txt')),
  language TEXT NOT NULL DEFAULT 'auto' CHECK (language IN ('he','en','auto')),

  private_mode BOOLEAN NOT NULL DEFAULT TRUE,

  original_filename TEXT,
  mime_type TEXT,
  title TEXT,
  author TEXT,
  page_count INT CHECK (page_count IS NULL OR page_count >= 0),
  detected_language TEXT CHECK (detected_language IS NULL OR detected_language IN ('he','en')),

  text_storage_ref TEXT,
  text_sha256 TEXT,
  file_storage_ref TEXT,

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  deleted_at TIMESTAMP,
  expires_at TIMESTAMP
);

CREATE INDEX idx_documents_user_created ON documents(user_id, created_at);

-- 4) Analysis Runs
CREATE TABLE analysis_runs (
  run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,

  status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed')),

  model_version TEXT NOT NULL,
  runtime_ms INT CHECK (runtime_ms IS NULL OR runtime_ms >= 0),

  -- Clean-text score: % of characters NOT flagged (union of finding spans,
  -- overlaps merged), computed by the backend at analysis time. NULL for
  -- legacy/failed runs. See db/migrations/013_add_analysis_run_score.sql.
  score NUMERIC(5,2) CHECK (score IS NULL OR (score >= 0 AND score <= 100)),

  config_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,

  started_at TIMESTAMP,
  finished_at TIMESTAMP,

  error_code TEXT,
  error_message TEXT
);

CREATE INDEX idx_runs_document ON analysis_runs(document_id);
CREATE INDEX idx_runs_status ON analysis_runs(status);

-- 4b) Analysis Jobs (document-queue scheduling layer — CONTRACT-JOBS).
-- Distinct from analysis_runs (the execution record); links to a run via
-- run_id once the worker executes it. Redis holds the scheduling index; this
-- table is the durable source of truth. See app/modules/queue/scheduling_index.py.
CREATE TABLE analysis_jobs (
  job_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id     TEXT NOT NULL,
  document_id   UUID NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
  doc_length    INT NOT NULL CHECK (doc_length >= 0),
  urgent        BOOLEAN NOT NULL DEFAULT FALSE,
  status        TEXT NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued','running','done','failed','cancelled')),
  run_id        UUID REFERENCES analysis_runs(run_id) ON DELETE SET NULL,
  error_message TEXT,
  submitted_at  TIMESTAMP NOT NULL DEFAULT NOW(),
  started_at    TIMESTAMP,
  finished_at   TIMESTAMP
);
CREATE INDEX idx_jobs_status ON analysis_jobs(status);
CREATE INDEX idx_jobs_client ON analysis_jobs(client_id, status);
-- At most one queued/running job per document (migration 014). A double-clicked
-- "Re-analyze" fired four concurrent requests and created four jobs; the
-- handler's check-then-insert cannot close that race on its own, so the
-- guarantee is here and the handler turns the violation into a 409.
CREATE UNIQUE INDEX uq_active_job_per_document
  ON analysis_jobs (document_id)
  WHERE status IN ('queued', 'running');

-- 5) Guideline Sources (must precede rules and suggestions which FK into it)
CREATE TABLE guideline_sources (
  source_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  publisher TEXT,
  url TEXT,
  last_reviewed_at TIMESTAMP,
  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- 6) Rules (DB-driven detection patterns for the hybrid rule engine)
CREATE TABLE rules (
  rule_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  language TEXT NOT NULL CHECK (language IN ('he','en')),
  name TEXT NOT NULL,
  description TEXT,

  category TEXT NOT NULL,
  default_severity TEXT NOT NULL DEFAULT 'medium'
    CHECK (default_severity IN ('low','medium','high')),

  pattern_type TEXT NOT NULL,
  pattern_value TEXT NOT NULL,

  example_bad TEXT,
  example_good TEXT,

  is_enabled BOOLEAN NOT NULL DEFAULT TRUE,

  source_id UUID REFERENCES guideline_sources(source_id) ON DELETE SET NULL,

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_rules_language ON rules(language);
CREATE INDEX idx_rules_enabled  ON rules(is_enabled);

-- 8) Findings
CREATE TABLE findings (
  finding_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id UUID NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,

  category TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('low','medium','high')),

  start_idx INT NOT NULL CHECK (start_idx >= 0),
  end_idx INT NOT NULL CHECK (end_idx > start_idx),

  confidence DOUBLE PRECISION CHECK (confidence IS NULL OR (confidence BETWEEN 0 AND 1)),

  explanation TEXT,
  rule_id UUID REFERENCES rules(rule_id) ON DELETE SET NULL,
  excerpt_redacted TEXT,

  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_findings_run ON findings(run_id);

-- 9) Suggestions
CREATE TABLE suggestions (
  suggestion_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  finding_id UUID NOT NULL REFERENCES findings(finding_id) ON DELETE CASCADE,

  language TEXT NOT NULL CHECK (language IN ('he','en')),
  replacement_text TEXT NOT NULL,
  rationale TEXT,

  source_id UUID REFERENCES guideline_sources(source_id) ON DELETE SET NULL,

  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_suggestions_finding ON suggestions(finding_id);

-- 10) Glossary
CREATE TABLE glossary_terms (
  term_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  language TEXT NOT NULL CHECK (language IN ('he','en')),
  term TEXT NOT NULL,
  definition TEXT,
  inclusive_alternative TEXT,

  tags JSONB NOT NULL DEFAULT '[]'::jsonb,

  source_id UUID REFERENCES guideline_sources(source_id) ON DELETE SET NULL,

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW(),

  UNIQUE(language, term)
);

CREATE INDEX idx_glossary_language ON glossary_terms(language);

-- 11) Report Exports
CREATE TABLE report_exports (
  export_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id UUID NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,

  format TEXT NOT NULL CHECK (format IN ('pdf','docx','json')),
  storage_ref TEXT NOT NULL,

  anonymized BOOLEAN NOT NULL DEFAULT TRUE,

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  expires_at TIMESTAMP
);

CREATE INDEX idx_exports_run ON report_exports(run_id);

-- 12) Feedback
CREATE TABLE feedback (
  feedback_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  -- run_id and finding_id are nullable: feedback can be submitted for in-memory
  -- analyses (private mode / DB not connected) where no run was persisted.
  run_id UUID REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
  finding_id UUID REFERENCES findings(finding_id) ON DELETE SET NULL,
  -- CASCADE: a vote belongs to the voter. Under SET NULL a deleted account's
  -- votes stayed and still counted, and they fell outside the one-vote-per-user
  -- index (it is partial on user_id IS NOT NULL), so they could never be
  -- reconciled either.
  user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,

  feedback_type TEXT NOT NULL
    CHECK (feedback_type IN ('helpful','false_positive','false_negative')),

  -- Raw vote captured from the UI (up/down). feedback_type is the semantic label.
  vote TEXT CHECK (vote IN ('up','down')),

  flagged_text TEXT,
  severity TEXT,
  start_idx INT,
  end_idx INT,

  comment TEXT,
  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_feedback_run ON feedback(run_id);
CREATE INDEX idx_feedback_finding ON feedback(finding_id);
CREATE INDEX idx_feedback_type ON feedback(feedback_type);

-- One vote per (finding, user): a repeat vote is a change of opinion, not a
-- second data point, so the admin dashboard's totals can't be inflated by
-- re-voting. Partial because guest votes (user_id NULL) and votes stripped of
-- attribution by the ownership gate (finding_id NULL) are anonymous and cannot
-- be deduplicated. See db/migrations/015_feedback_one_vote_per_finding.sql.
CREATE UNIQUE INDEX uq_feedback_one_vote_per_finding
  ON feedback (finding_id, user_id)
  WHERE finding_id IS NOT NULL AND user_id IS NOT NULL;

-- 13) Usage Events
CREATE TABLE usage_events (
  event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  user_id UUID REFERENCES users(user_id) ON DELETE SET NULL,

  event_type TEXT NOT NULL,
  event_at TIMESTAMP NOT NULL DEFAULT NOW(),

  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX idx_events_type_time ON usage_events(event_type, event_at);

-- 14) Audit Log
CREATE TABLE audit_log (
  audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  -- Deliberately SET NULL, not CASCADE: an audit trail that disappears when the
  -- actor is deleted is not an audit trail. The row survives, anonymised.
  actor_user_id UUID REFERENCES users(user_id) ON DELETE SET NULL,

  action TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id UUID,

  at TIMESTAMP NOT NULL DEFAULT NOW(),
  ip_hash TEXT,
  details_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX idx_audit_actor_time ON audit_log(actor_user_id, at);

-- 15) Model Performance Metrics
-- Stores per-request vLLM inference metrics for admin monitoring.
-- Persisted for ALL analyses (including private_mode=True) — privacy mode
-- protects text content, not aggregate timing data. run_id is omitted
-- intentionally to keep this table fully decoupled from the documents/runs flow.
CREATE TABLE model_metrics (
  metric_id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),

  analysis_mode         TEXT NOT NULL
    CHECK (analysis_mode IN ('llm')),

  total_sentences       INT  NOT NULL DEFAULT 0,
  llm_calls             INT  NOT NULL DEFAULT 0,
  llm_successes         INT  NOT NULL DEFAULT 0,
  llm_errors            INT  NOT NULL DEFAULT 0,
  llm_timeouts          INT  NOT NULL DEFAULT 0,
  circuit_breaker_trips INT  NOT NULL DEFAULT 0,

  avg_latency_ms        FLOAT,
  min_latency_ms        FLOAT,
  max_latency_ms        FLOAT,

  total_runtime_ms      INT,

  created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_model_metrics_created_at ON model_metrics(created_at DESC);

-- 16) Forum (Epic C — posts, comments, reactions, DMs, notifications)
CREATE TABLE forum_posts (
  post_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  title TEXT NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
  body  TEXT NOT NULL CHECK (char_length(body)  BETWEEN 1 AND 10000),

  media_ref  TEXT,
  media_type TEXT CHECK (media_type IN ('image','video')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_forum_posts_created ON forum_posts(created_at DESC);

CREATE TABLE forum_comments (
  comment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  post_id UUID NOT NULL REFERENCES forum_posts(post_id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 5000),

  media_ref  TEXT,
  media_type TEXT CHECK (media_type IN ('image','video')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_forum_comments_post ON forum_comments(post_id, created_at);

-- Polymorphic target (post/comment) — integrity enforced in app code;
-- UNIQUE gives one reaction per user per target (toggle = upsert/delete).
CREATE TABLE forum_reactions (
  reaction_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  target_type TEXT NOT NULL CHECK (target_type IN ('post','comment')),
  target_id UUID NOT NULL,
  reaction TEXT NOT NULL CHECK (reaction IN ('like','dislike')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),

  UNIQUE(user_id, target_type, target_id)
);
CREATE INDEX idx_forum_reactions_target ON forum_reactions(target_type, target_id);

CREATE TABLE direct_messages (
  message_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  sender_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
  recipient_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 5000),

  media_ref  TEXT,
  media_type TEXT CHECK (media_type IN ('image','video')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  read_at    TIMESTAMP,

  -- "Delete for me": user ids that have hidden this message from their own view.
  -- The row survives so the other party still sees it. "Delete for everyone" is a
  -- hard DELETE instead, and is only allowed while the recipient hasn't read it.
  deleted_by UUID[] NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_dm_conversation ON direct_messages(sender_id, recipient_id, created_at);
CREATE INDEX idx_dm_recipient    ON direct_messages(recipient_id, created_at);

CREATE TABLE forum_notifications (
  notification_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  type TEXT NOT NULL CHECK (type IN ('dm','reaction')),
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,

  read_at TIMESTAMP,
  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_forum_notifications_user ON forum_notifications(user_id, created_at DESC);

-- Privacy constraint
ALTER TABLE documents
ADD CONSTRAINT chk_private_storage
CHECK (
  (private_mode = TRUE AND text_storage_ref IS NULL)
  OR
  (private_mode = FALSE)
);

-- updated_at trigger
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_users_updated
BEFORE UPDATE ON users
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_glossary_updated
BEFORE UPDATE ON glossary_terms
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_rules_updated
BEFORE UPDATE ON rules
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_forum_posts_updated
BEFORE UPDATE ON forum_posts
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMIT;
