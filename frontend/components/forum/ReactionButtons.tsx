'use client';

import { useState } from 'react';
import { ThumbsDown, ThumbsUp } from 'lucide-react';
import { setReaction, type ReactionValue } from '@/lib/api/forum';

interface ReactionButtonsProps {
  targetType: 'post' | 'comment';
  targetId: string;
  likes: number;
  dislikes: number;
  myReaction: ReactionValue;
  isHe: boolean;
  // Notifies the parent of the authoritative counts after a successful toggle,
  // so any sibling display (e.g. PostCard's aggregate summary) can stay in sync.
  onChange?: (counts: { likes: number; dislikes: number; myReaction: ReactionValue }) => void;
  // 'inline' (default): compact icon + count, for comments / post detail.
  // 'spread': full-width Facebook-style Like/Dislike labels (no count) — the
  // count lives in a separate summary row above. Used by the forum feed card.
  variant?: 'inline' | 'spread';
}

// Self-contained like/dislike widget (T-C1.3): owns its own counts after the
// first PUT response, so feed cards / post detail / comments can drop it in
// with just their initial server-rendered counts — no parent state wiring.
export function ReactionButtons({ targetType, targetId, likes, dislikes, myReaction, isHe, onChange, variant = 'inline' }: ReactionButtonsProps) {
  const [counts, setCounts] = useState({ likes, dislikes, myReaction });
  const [pending, setPending] = useState(false);

  async function react(value: 'like' | 'dislike') {
    if (pending) return;
    const next: ReactionValue = counts.myReaction === value ? null : value;
    setPending(true);
    try {
      const result = await setReaction(targetType, targetId, next);
      const updated = { likes: result.likes, dislikes: result.dislikes, myReaction: result.my_reaction };
      setCounts(updated);
      onChange?.(updated);
    } catch {
      // ponytail: best-effort UI action — counts simply stay as they were on failure
    } finally {
      setPending(false);
    }
  }

  if (variant === 'spread') {
    // Full-width Like / Dislike labels (no count) — sit in PostCard's action row
    // as flex-1 cells alongside the Comment button.
    return (
      <>
        <button
          type="button"
          onClick={() => react('like')}
          disabled={pending}
          aria-pressed={counts.myReaction === 'like'}
          aria-label={isHe ? 'לייק' : 'Like'}
          className={`flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-sm font-medium transition-colors disabled:opacity-50 hover:bg-slate-100 dark:hover:bg-slate-800 ${
            counts.myReaction === 'like'
              ? 'text-pride-purple font-semibold'
              : 'text-slate-500 dark:text-slate-400'
          }`}
        >
          <ThumbsUp className="h-4 w-4" />
          {isHe ? 'לייק' : 'Like'}
        </button>
        <button
          type="button"
          onClick={() => react('dislike')}
          disabled={pending}
          aria-pressed={counts.myReaction === 'dislike'}
          aria-label={isHe ? 'דיסלייק' : 'Dislike'}
          className={`flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-sm font-medium transition-colors disabled:opacity-50 hover:bg-slate-100 dark:hover:bg-slate-800 ${
            counts.myReaction === 'dislike'
              ? 'text-red-500 font-semibold'
              : 'text-slate-500 dark:text-slate-400'
          }`}
        >
          <ThumbsDown className="h-4 w-4" />
          {isHe ? 'דיסלייק' : 'Dislike'}
        </button>
      </>
    );
  }

  return (
    <div className="flex items-center gap-3">
      <button
        type="button"
        onClick={() => react('like')}
        disabled={pending}
        aria-pressed={counts.myReaction === 'like'}
        aria-label={isHe ? 'לייק' : 'Like'}
        className={`flex items-center gap-1 text-xs transition-colors disabled:opacity-50 ${
          counts.myReaction === 'like'
            ? 'text-pride-purple font-semibold'
            : 'text-slate-500 dark:text-slate-400 hover:text-pride-purple'
        }`}
      >
        <ThumbsUp className="w-3.5 h-3.5" />
        {counts.likes}
      </button>
      <button
        type="button"
        onClick={() => react('dislike')}
        disabled={pending}
        aria-pressed={counts.myReaction === 'dislike'}
        aria-label={isHe ? 'דיסלייק' : 'Dislike'}
        className={`flex items-center gap-1 text-xs transition-colors disabled:opacity-50 ${
          counts.myReaction === 'dislike'
            ? 'text-red-500 font-semibold'
            : 'text-slate-500 dark:text-slate-400 hover:text-red-500'
        }`}
      >
        <ThumbsDown className="w-3.5 h-3.5" />
        {counts.dislikes}
      </button>
    </div>
  );
}
