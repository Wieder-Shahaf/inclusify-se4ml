import { mutate } from 'swr';

// The two SWR keys the My Analyses screen reads. It joins them per row —
// documents supplies the lifecycle status, history supplies the score and
// findings count — so anything that changes the user's work must revalidate
// BOTH. Refreshing one leaves half-updated rows (a finished job still showing
// as running, or a completed row stuck on a dash).
export const MY_DOCUMENTS_KEY = 'my-documents';
export const MY_HISTORY_KEY = 'my-history';

// Call after work is created or completes. My Analyses only polls while it can
// already see an active job, so a page that loaded before the work existed has
// no other way to find out about it.
export function refreshMyAnalyses() {
  mutate(MY_DOCUMENTS_KEY);
  mutate(MY_HISTORY_KEY);
}
