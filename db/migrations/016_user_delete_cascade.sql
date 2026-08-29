-- 016: deleting a user removes that user's data.
--
-- documents.user_id was ON DELETE SET NULL. DELETE /users/{id} (fastapi-users)
-- therefore removed the account and left every document behind with user_id
-- NULL — along with its analysis_runs, findings and analysis_jobs, which
-- cascade from the document and so were never reached. The rows belonged to
-- nobody, appeared in no personal area, and still counted in any global
-- aggregate. The forum tables, direct_messages and oauth_accounts already
-- cascaded; documents and feedback were the gap.
--
-- feedback.user_id likewise: a vote belongs to the voter, and orphaned votes
-- sat outside the one-vote-per-user index (partial on user_id IS NOT NULL), so
-- nothing could reconcile them afterwards.
--
-- audit_log.actor_user_id is deliberately NOT changed. An audit trail that
-- deletes itself when the actor is deleted is not an audit trail.
--
-- Blob storage is not reachable from a foreign key. Removing the stored text
-- and original files is done by UserManager.on_before_delete, which deletes the
-- refs no surviving document still references (blobs are content-addressed, so
-- a ref shared with another document must be kept).
--
-- NOT cleaned up here: documents already orphaned by a user deletion that
-- happened BEFORE this migration. user_id IS NULL is also how a legitimate
-- guest upload is stored, so the two are indistinguishable after the fact and
-- deleting them wholesale would destroy real guest data. This migration fixes
-- the behaviour from here on; any pre-existing orphans have to be identified
-- and removed by hand.
--
-- Applied idempotently at backend startup by _migrate_user_delete_cascade() in
-- app/main.py; this file is the canonical record.

-- Idempotent by construction: each block looks up the live constraint by the
-- (table, referenced table) pair rather than assuming Postgres' default name,
-- and only rewrites it when its delete rule is not already CASCADE ('c').
DO $$
DECLARE target_constraint text;
BEGIN
  SELECT c.conname INTO target_constraint
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_class r ON r.oid = c.confrelid
   WHERE t.relname = 'documents'
     AND r.relname = 'users'
     AND c.contype = 'f'
     AND c.confdeltype <> 'c';

  IF target_constraint IS NOT NULL THEN
    EXECUTE format('ALTER TABLE documents DROP CONSTRAINT %I', target_constraint);
    ALTER TABLE documents
      ADD CONSTRAINT documents_user_id_fkey
      FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE;
  END IF;
END $$;

DO $$
DECLARE target_constraint text;
BEGIN
  SELECT c.conname INTO target_constraint
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_class r ON r.oid = c.confrelid
   WHERE t.relname = 'feedback'
     AND r.relname = 'users'
     AND c.contype = 'f'
     AND c.confdeltype <> 'c';

  IF target_constraint IS NOT NULL THEN
    EXECUTE format('ALTER TABLE feedback DROP CONSTRAINT %I', target_constraint);
    ALTER TABLE feedback
      ADD CONSTRAINT feedback_user_id_fkey
      FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE;
  END IF;
END $$;
