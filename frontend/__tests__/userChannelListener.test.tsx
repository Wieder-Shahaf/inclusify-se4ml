import React from 'react';
import { render } from '@testing-library/react';

/**
 * Regression: the backend publishes `report_ready` on the per-user socket when
 * a queued document finishes, but nothing on the client consumed it -- the
 * envelope arrived and was dropped, so the user saw nothing until they happened
 * to be on My Analyses, which polls. The guidelines require the client to be
 * notified the moment a report is ready.
 *
 * The listener was also mounted only when the forum flag was on, which killed
 * queue notifications entirely whenever the forum was off (NFR-X9: each feature
 * gates independently).
 */

let capturedHandlers: Record<string, (msg: unknown) => void> = {};
jest.mock('@/hooks/useUserChannel', () => ({
  useUserChannel: (handlers: Record<string, (msg: unknown) => void>) => {
    capturedHandlers = handlers;
  },
}));

const mockMutate = jest.fn();
jest.mock('swr', () => ({ mutate: (key: string) => mockMutate(key) }));

const mockToast = jest.fn();
jest.mock('sonner', () => ({ toast: { message: (...a: unknown[]) => mockToast(...a) } }));

jest.mock('@/lib/notificationSound', () => ({
  armNotificationSound: jest.fn(),
  playNotificationSound: jest.fn(),
}));

const mockRefresh = jest.fn();
jest.mock('@/lib/api/forum', () => ({ useNotifications: () => ({ refresh: mockRefresh }) }));

jest.mock('@/components/forum/NotificationBell', () => ({
  notificationText: () => 'a forum notification',
}));

jest.mock('next-intl', () => ({ useLocale: () => 'en' }));

import { UserChannelListener } from '@/components/UserChannelListener';

describe('UserChannelListener', () => {
  beforeEach(() => {
    capturedHandlers = {};
    jest.clearAllMocks();
  });

  it('subscribes to report_ready, not just forum notifications', () => {
    render(<UserChannelListener forum queue />);
    expect(Object.keys(capturedHandlers).sort()).toEqual(['notification', 'report_ready']);
  });

  it('refreshes both My Analyses lists when a report lands', () => {
    render(<UserChannelListener forum queue />);
    capturedHandlers.report_ready({ event: 'report_ready', document_id: 'doc-1' });

    expect(mockMutate).toHaveBeenCalledWith('my-documents');
    expect(mockMutate).toHaveBeenCalledWith('my-history');
    expect(mockToast).toHaveBeenCalled();
  });

  it('handles report_ready even when the forum is disabled', () => {
    render(<UserChannelListener forum={false} queue />);
    capturedHandlers.report_ready({ event: 'report_ready', document_id: 'doc-1' });

    expect(mockMutate).toHaveBeenCalledWith('my-documents');
  });

  it('ignores each event when its own feature is off', () => {
    render(<UserChannelListener forum queue={false} />);
    capturedHandlers.report_ready({ event: 'report_ready', document_id: 'doc-1' });
    expect(mockMutate).not.toHaveBeenCalled();

    capturedHandlers.notification({ notification: { id: 'n1' } });
    expect(mockRefresh).toHaveBeenCalled();
  });
});
