-- 012: per-user "delete for me" on direct messages.
-- deleted_by holds the ids that have hidden a message from their own view; the
-- row survives so the other party keeps it. "Delete for everyone" stays a hard
-- DELETE (allowed only while the recipient hasn't read the sender's messages).
ALTER TABLE direct_messages
  ADD COLUMN IF NOT EXISTS deleted_by UUID[] NOT NULL DEFAULT '{}';
