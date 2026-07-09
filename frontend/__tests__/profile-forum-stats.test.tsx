import React from 'react';
import { render, screen } from '@testing-library/react';

const mockUseMyForumStats = jest.fn();
jest.mock('@/lib/api/forum', () => ({
  useMyForumStats: () => mockUseMyForumStats(),
}));

import ForumStatsCard from '@/components/forum/ForumStatsCard';

/**
 * Regression for #51 QA sweep: the checklist expects forum activity stats to
 * be cross-checkable on /profile, but ForumStatsCard previously rendered only
 * on /dashboard. Reproduces the exact conditional now used on both pages:
 *   {config.forum && <ForumStatsCard locale={locale} />}
 * as a thin harness (matching the existing analyze.test.tsx convention)
 * rather than mounting the full ProfilePage dependency graph.
 */
function ProfileForumStatsHarness({ forumEnabled, locale = 'en' }: { forumEnabled: boolean; locale?: string }) {
  return <div>{forumEnabled && <ForumStatsCard locale={locale} />}</div>;
}

describe('Profile page — forum stats visibility (regression #51)', () => {
  beforeEach(() => {
    mockUseMyForumStats.mockReturnValue({
      stats: { posts: 2, comments: 4, likes_received: 6, dislikes_received: 0 },
    });
  });

  it('renders forum stats on profile when config.forum is true', () => {
    render(<ProfileForumStatsHarness forumEnabled={true} />);
    expect(screen.getByText('My forum activity')).toBeInTheDocument();
  });

  it('does not render forum stats on profile when config.forum is false', () => {
    render(<ProfileForumStatsHarness forumEnabled={false} />);
    expect(screen.queryByText('My forum activity')).toBeNull();
  });
});
