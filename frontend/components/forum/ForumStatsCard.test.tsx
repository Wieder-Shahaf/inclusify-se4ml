import React from 'react';
import { render, screen } from '@testing-library/react';
import ForumStatsCard from './ForumStatsCard';

const mockUseMyForumStats = jest.fn();
jest.mock('@/lib/api/forum', () => ({
  useMyForumStats: () => mockUseMyForumStats(),
}));

describe('ForumStatsCard', () => {
  it('renders posts/comments/likes/dislikes when stats are loaded', () => {
    mockUseMyForumStats.mockReturnValue({
      stats: { posts: 3, comments: 5, likes_received: 7, dislikes_received: 1 },
    });

    render(<ForumStatsCard locale="en" />);

    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
    expect(screen.getByText('7')).toBeInTheDocument();
    expect(screen.getByText('1')).toBeInTheDocument();
    expect(screen.getByText('My forum activity')).toBeInTheDocument();
  });

  it('renders Hebrew labels for locale=he', () => {
    mockUseMyForumStats.mockReturnValue({
      stats: { posts: 1, comments: 0, likes_received: 0, dislikes_received: 0 },
    });

    render(<ForumStatsCard locale="he" />);

    expect(screen.getByText('הפעילות שלי בפורום')).toBeInTheDocument();
  });

  it('renders nothing while stats have not loaded yet', () => {
    mockUseMyForumStats.mockReturnValue({ stats: undefined });

    const { container } = render(<ForumStatsCard locale="en" />);

    expect(container).toBeEmptyDOMElement();
  });
});
