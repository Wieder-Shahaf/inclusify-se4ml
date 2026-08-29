'use client';

import { Loader2 } from 'lucide-react';

// Shared moderation feedback for post / comment / DM composers (kit 08/09):
// an inline "checking" spinner while a submit is in flight (with the cold-start
// wait spelled out, since moderation is fail-closed), and an inline red
// banner (not just a toast) when the LLM moderation returns a 422 block.
// New copy — no existing i18n keys for these strings.
export function ModerationStatus({
  checking,
  blockedReason,
  isHe,
}: {
  checking: boolean;
  blockedReason: string | null;
  isHe: boolean;
}) {
  if (checking) {
    // Moderation is fail-closed: nothing publishes until the model returns a
    // real verdict, and a scale-to-zero GPU cold start makes that take minutes.
    // Say so here, or the wait reads as a hung form and people navigate away.
    return (
      <div className="flex items-start gap-2 text-xs text-pride-purple" aria-live="polite">
        <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin" />
        <span>
          {isHe ? 'בודקים את התוכן לשפה מכילה…' : 'Checking content for inclusive language…'}
          <span className="block opacity-80">
            {isHe
              ? 'הבדיקה עשויה להימשך עד כמה דקות בזמן שהמודל מתחיל לפעול. אל תסגרו את החלון.'
              : 'This can take up to a few minutes while the model starts up. Please keep this window open.'}
          </span>
        </span>
      </div>
    );
  }
  if (blockedReason) {
    return (
      <div className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-600 dark:bg-red-950/40 dark:text-red-400">
        {blockedReason}
      </div>
    );
  }
  return null;
}
