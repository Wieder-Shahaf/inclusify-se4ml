/**
 * Regression: after a batch upload the confirmation screen's "Go to My
 * Analyses" link is live immediately, while the upload POST is still in
 * flight. Users clicked it, landed before their documents existed, and the
 * page stayed empty until they reloaded by hand — it only polls while it can
 * already SEE an active job, so a list that loaded empty never refetched.
 *
 * The fix refreshes both keys once the upload resolves. Both matter: the page
 * joins documents (lifecycle status) with history (score, findings) per row,
 * so refreshing one alone leaves half-updated rows.
 */
const mockMutate = jest.fn();
jest.mock('swr', () => ({ mutate: (key: string) => mockMutate(key) }));

import { refreshMyAnalyses, MY_DOCUMENTS_KEY, MY_HISTORY_KEY } from '@/lib/myAnalyses';

describe('refreshMyAnalyses', () => {
  beforeEach(() => mockMutate.mockClear());

  it('revalidates both keys My Analyses reads', () => {
    refreshMyAnalyses();
    expect(mockMutate).toHaveBeenCalledWith(MY_DOCUMENTS_KEY);
    expect(mockMutate).toHaveBeenCalledWith(MY_HISTORY_KEY);
    expect(mockMutate).toHaveBeenCalledTimes(2);
  });

  it('uses the same key strings the page subscribes with', () => {
    // The page calls useSWR with these constants; a rename that touched only
    // one side would silently stop every refresh from landing.
    expect(MY_DOCUMENTS_KEY).toBe('my-documents');
    expect(MY_HISTORY_KEY).toBe('my-history');
  });
});
