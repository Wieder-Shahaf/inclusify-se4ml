'use client';

import { useEffect } from 'react';
import { useLocale } from 'next-intl';
import { toast } from 'sonner';
import { useUserChannel } from '@/hooks/useUserChannel';
import { armNotificationSound, playNotificationSound } from '@/lib/notificationSound';
import { useNotifications, type ForumNotification } from '@/lib/api/forum';
import { notificationText } from './NotificationBell';

// Owns the per-user notification WS side effects: refresh the unread count,
// play a sound, and show exactly ONE toast per incoming notification. Mounted
// once by the Navbar (the two responsive NotificationBell instances are now
// display-only) so a single message never fires multiple popups.
export function NotificationListener() {
  const isHe = useLocale() === 'he';
  const { refresh } = useNotifications();

  // Unlock the notification sound on the first user gesture (autoplay policy).
  useEffect(() => { armNotificationSound(); }, []);

  useUserChannel({
    notification: (msg) => {
      const n: ForumNotification | undefined = msg?.notification;
      if (!n) return;
      refresh();
      playNotificationSound();
      toast.message(notificationText(n, isHe));
    },
  });

  return null;
}
