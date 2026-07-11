'use client';

import { Loader2 } from 'lucide-react';

// Shared moderation feedback for post / comment / DM composers (kit 08/09):
// an inline "checking" spinner while a submit is in flight, and an inline red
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
    return (
      <div className="flex items-center gap-2 text-xs text-pride-purple">
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
        {isHe ? 'בודקים את התוכן לשפה מכילה…' : 'Checking content for inclusive language…'}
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
