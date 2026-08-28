'use client';

import { useEffect } from 'react';
import { useLocale } from 'next-intl';
import { mutate } from 'swr';
import { toast } from 'sonner';
import { useUserChannel } from '@/hooks/useUserChannel';
import { armNotificationSound, playNotificationSound } from '@/lib/notificationSound';
import { useNotifications, type ForumNotification } from '@/lib/api/forum';
import { notificationText } from '@/components/forum/NotificationBell';

// Owns the ONE per-user WebSocket and every side effect on it. Mounted once by
// the Navbar so a single message never fires multiple popups.
//
// It carries two independent features, so it is gated on either being enabled
// rather than on `config.forum` alone: it was previously mounted only with the
// forum on, which meant queue notifications were dead whenever the forum flag
// was off, and dropped even when it was on because nothing handled them.
export function UserChannelListener({ forum, queue }: { forum: boolean; queue: boolean }) {
  const isHe = useLocale() === 'he';
  const locale = isHe ? 'he' : 'en';
  // Gated: this hook polls /api/v1/forum/notifications every 30s, and that
  // endpoint 404s while FEATURE_FORUM is off. This component mounts whenever
  // either feature is on, so in queue-only mode it must not start the poll.
  const { refresh } = useNotifications(forum);

  // Unlock the notification sound on the first user gesture (autoplay policy).
  useEffect(() => { armNotificationSound(); }, []);

  useUserChannel({
    notification: (msg) => {
      if (!forum) return;
      const n: ForumNotification | undefined = msg?.notification;
      if (!n) return;
      refresh();
      playNotificationSound();
      toast.message(notificationText(n, isHe));
    },
    // Epic B: the worker finished a queued document. Refresh the two lists My
    // Analyses reads so the finished row appears immediately, wherever the user
    // happens to be -- the page's own 3s poll only runs while that page is open
    // and it already knows a job is active.
    report_ready: () => {
      if (!queue) return;
      mutate('my-documents');
      mutate('my-history');
      playNotificationSound();
      toast.message(isHe ? 'הניתוח שלך מוכן' : 'Your analysis is ready', {
        action: {
          label: isHe ? 'הצג' : 'View',
          onClick: () => { window.location.href = `/${locale}/history`; },
        },
      });
    },
  });

  return null;
}
