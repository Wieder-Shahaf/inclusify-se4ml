'use client';

import { useLocale } from 'next-intl';
import Link from 'next/link';
import { Bell } from 'lucide-react';
import { toast } from 'sonner';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useUserChannel } from '@/hooks/useUserChannel';
import { markNotificationsRead, useNotifications, type ForumNotification } from '@/lib/api/forum';

function notificationHref(locale: string, n: ForumNotification): string {
  if (n.type === 'dm') return `/${locale}/forum/messages`;
  if (n.payload.post_id) return `/${locale}/forum/${n.payload.post_id}`;
  return `/${locale}/forum`;
}

function notificationText(n: ForumNotification, isHe: boolean): string {
  if (n.type === 'dm') {
    return isHe
      ? `הודעה חדשה מ-${n.payload.from ?? 'משתמש'}`
      : `New message from ${n.payload.from ?? 'a user'}`;
  }
  const isDislike = n.payload.reaction === 'dislike';
  const isComment = n.payload.target_type === 'comment';
  if (isHe) {
    const verb = isDislike ? 'דיסלייק' : 'לייק';
    const target = isComment ? 'לתגובה' : 'לפוסט';
    return `מישהו עשה ${verb} ${target} שלך`;
  }
  const verb = isDislike ? 'disliked' : 'liked';
  return `Someone ${verb} your ${isComment ? 'comment' : 'post'}`;
}

// Bell + dropdown (T-C1.5, AC-C2): only rendered for logged-in users behind
// the forum flag (Navbar gates it, same as the Forum nav link). Live updates
// ride the shared per-user WS channel — a "notification" event just refetches
// + toasts, no separate socket handling here.
export function NotificationBell() {
  const locale = useLocale();
  const isHe = locale === 'he';
  const { notifications, unreadCount, refresh } = useNotifications();

  useUserChannel({
    notification: (msg) => {
      const n: ForumNotification | undefined = msg?.notification;
      if (!n) return;
      refresh();
      toast.message(notificationText(n, isHe));
    },
  });

  async function handleOpenChange(open: boolean) {
    if (open && unreadCount > 0) {
      await markNotificationsRead();
      refresh();
    }
  }

  return (
    <DropdownMenu onOpenChange={handleOpenChange}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="btn-ghost relative min-h-11 px-2.5"
          aria-label={isHe ? 'התראות' : 'Notifications'}
        >
          <Bell className="w-4 h-4" />
          {unreadCount > 0 && (
            <span className="absolute -top-1 -end-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-pride-pink px-1 text-[10px] font-semibold text-white">
              {unreadCount > 9 ? '9+' : unreadCount}
            </span>
          )}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[300px]">
        <DropdownMenuLabel>{isHe ? 'התראות' : 'Notifications'}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {notifications.length === 0 ? (
          <p className="px-3 py-4 text-center text-xs text-slate-400">
            {isHe ? 'אין התראות עדיין' : 'No notifications yet'}
          </p>
        ) : (
          notifications.map((n) => (
            <DropdownMenuItem key={n.notification_id} asChild>
              <Link href={notificationHref(locale, n)} className="flex flex-col items-start gap-0.5">
                <span className="text-sm">{notificationText(n, isHe)}</span>
                {n.type === 'dm' && n.payload.preview && (
                  <span className="w-full truncate text-xs text-slate-400">{n.payload.preview}</span>
                )}
              </Link>
            </DropdownMenuItem>
          ))
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
