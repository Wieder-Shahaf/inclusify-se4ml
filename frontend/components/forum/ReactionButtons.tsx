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
}

// Self-contained like/dislike widget (T-C1.3): owns its own counts after the
// first PUT response, so feed cards / post detail / comments can drop it in
// with just their initial server-rendered counts — no parent state wiring.
export function ReactionButtons({ targetType, targetId, likes, dislikes, myReaction, isHe, onChange }: ReactionButtonsProps) {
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
