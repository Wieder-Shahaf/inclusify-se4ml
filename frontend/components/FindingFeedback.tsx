'use client';

import { ThumbsUp, ThumbsDown } from 'lucide-react';

import { cn } from '@/lib/utils';
import { submitFeedback, type FindingDetail } from '@/lib/api/client';

// Per-finding feedback (thumbs up/down) on a STORED run. This is the same
// `submitFeedback` seam the analyze-page side panel uses; the difference is
// that here run_id and finding_id are real persisted rows the caller owns, so
// the backend's ownership gate attributes the vote instead of dropping it to
// anonymous. Without this, the admin Feedback tab only ever saw votes from the
// live analyze session and stayed empty for everything in My Analyses.
//
// A vote is the user's CURRENT opinion, not an event: re-voting REPLACES the
// previous one (upsert onto uq_feedback_one_vote_per_finding, migration 015),
// so the admin totals can't be inflated by clicking twice. That is also why
// both buttons stay on screen after voting — the user can correct a misclick.
export function FindingFeedback({
  finding,
  runId,
  vote,
  onVote,
  isHe,
}: {
  finding: FindingDetail;
  runId: string;
  vote: 'up' | 'down' | undefined;
  onVote: (findingId: string, vote: 'up' | 'down') => void;
  isHe: boolean;
}) {
  const handleVote = (v: 'up' | 'down') => {
    if (vote === v) return; // same opinion again — nothing to record
    onVote(finding.finding_id, v);
    submitFeedback({
      vote: v,
      // flagged_text is capped at 500 chars server-side; a longer excerpt would
      // 422 and submitFeedback swallows errors, so the vote would vanish.
      flaggedText: (finding.excerpt ?? '').slice(0, 500),
      // The admin table styles both vocabularies (low/medium/high and
      // outdated/biased/...), so the stored DB grade goes through as-is.
      severity: finding.severity,
      startIdx: finding.start_idx,
      endIdx: finding.end_idx,
      findingId: finding.finding_id,
      runId,
    });
  };

  const base =
    'flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] font-medium transition-all';
  const idle = 'border-slate-200 dark:border-slate-600 text-slate-600 dark:text-slate-300';

  return (
    <div className="flex items-center gap-2 pt-1">
      <span className="text-[11px] text-slate-500 dark:text-slate-400 flex-1">
        {vote
          ? isHe
            ? 'תודה! אפשר לשנות את הדירוג.'
            : 'Thanks! You can change your rating.'
          : isHe
            ? 'האם הדגל הזה מועיל?'
            : 'Was this flag helpful?'}
      </span>
      <div className="flex gap-1.5 shrink-0">
        <button
          onClick={() => handleVote('up')}
          aria-label={isHe ? 'כן' : 'Yes'}
          aria-pressed={vote === 'up'}
          className={cn(
            base,
            vote === 'up'
              ? 'border-green-400 bg-green-50 text-green-700 dark:bg-green-900/20 dark:text-green-400'
              : cn(
                  idle,
                  'hover:border-green-400 hover:bg-green-50 hover:text-green-700 dark:hover:bg-green-900/20 dark:hover:text-green-400',
                ),
          )}
        >
          <ThumbsUp className="w-3 h-3" />
          {isHe ? 'כן' : 'Yes'}
        </button>
        <button
          onClick={() => handleVote('down')}
          aria-label={isHe ? 'לא' : 'No'}
          aria-pressed={vote === 'down'}
          className={cn(
            base,
            vote === 'down'
              ? 'border-rose-400 bg-rose-50 text-rose-700 dark:bg-rose-900/20 dark:text-rose-400'
              : cn(
                  idle,
                  'hover:border-rose-400 hover:bg-rose-50 hover:text-rose-700 dark:hover:bg-rose-900/20 dark:hover:text-rose-400',
                ),
          )}
        >
          <ThumbsDown className="w-3 h-3" />
          {isHe ? 'לא' : 'No'}
        </button>
      </div>
    </div>
  );
}
