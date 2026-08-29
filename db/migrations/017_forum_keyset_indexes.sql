-- 017: composite indexes matching the forum's keyset pagination order.
--
-- The feed, the comment list and the DM thread now page by (created_at, id)
-- instead of OFFSET. The existing indexes cover created_at alone, which still
-- works but leaves the tie-break column to be resolved by a sort; including the
-- id makes the ORDER BY an exact index order, so a page is a range scan whose
-- cost does not grow with how deep into the list the reader has gone. That is
-- the whole point of keyset paging — OFFSET n has to walk and discard n rows,
-- so page 50 costs fifty times page 1.
--
-- Applied idempotently at backend startup by _migrate_forum_keyset_indexes()
-- in app/main.py; this file is the canonical record. CREATE INDEX IF NOT
-- EXISTS makes re-running a no-op.

-- Feed: newest-first, post_id breaking timestamp ties.
CREATE INDEX IF NOT EXISTS idx_forum_posts_keyset
  ON forum_posts (created_at DESC, post_id DESC);

-- Comments read forward within one post, so this one is ASC.
CREATE INDEX IF NOT EXISTS idx_forum_comments_keyset
  ON forum_comments (post_id, created_at ASC, comment_id ASC);

-- DM thread. The thread predicate is an OR over both directions, so Postgres
-- uses one of these per branch; each is ordered the way the thread reads.
CREATE INDEX IF NOT EXISTS idx_dm_thread_keyset
  ON direct_messages (sender_id, recipient_id, created_at DESC, message_id DESC);
