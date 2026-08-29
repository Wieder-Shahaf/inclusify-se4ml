-- 015: one vote per (finding, user) — stop duplicate votes inflating the
-- admin Feedback tab's counts.
--
-- Every click of 👍/👎 inserted a new feedback row. Re-opening an analysis and
-- voting again on the same finding therefore counted twice, and the admin
-- dashboard's "helpful / false positive" totals drifted upward with no way to
-- tell a second opinion from a second click. The vote is meant to be one
-- user's current opinion of one finding, so that is what the table now stores:
-- repo.insert_feedback upserts onto this index, turning a repeat vote into a
-- change of the existing one.
--
-- The index is PARTIAL on purpose. Guest votes (user_id NULL) and votes whose
-- run/finding attribution was dropped by the ownership gate (finding_id NULL)
-- are anonymous and indistinguishable from each other, so they cannot be
-- meaningfully deduplicated -- constraining them would collapse every guest's
-- vote into a single row. Those stay plain inserts, bounded by the endpoint's
-- existing per-IP rate limit.
--
-- Applied idempotently at backend startup by _migrate_feedback_one_vote() in
-- app/main.py; this file is the canonical record.

-- Collapse pre-existing duplicates, keeping each user's most recent vote, so
-- the CREATE UNIQUE INDEX below can succeed on an existing database.
DELETE FROM feedback f
 WHERE f.finding_id IS NOT NULL
   AND f.user_id IS NOT NULL
   AND EXISTS (
         SELECT 1 FROM feedback k
          WHERE k.finding_id = f.finding_id
            AND k.user_id    = f.user_id
            AND (k.created_at, k.feedback_id) > (f.created_at, f.feedback_id)
       );

CREATE UNIQUE INDEX IF NOT EXISTS uq_feedback_one_vote_per_finding
  ON feedback (finding_id, user_id)
  WHERE finding_id IS NOT NULL AND user_id IS NOT NULL;
