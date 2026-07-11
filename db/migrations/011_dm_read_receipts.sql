-- 011: DM read receipts. read_at is stamped when the recipient opens the thread
-- (POST /api/v1/forum/dm/{other_user_id}/read); drives sent/read ticks + unread
-- counts. Applied idempotently at startup by _migrate_dm_read_receipts().
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS read_at TIMESTAMP;
