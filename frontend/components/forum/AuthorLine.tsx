'use client';

import { Clock } from 'lucide-react';
import { UserAvatar } from '@/components/auth/UserAvatar';
import { useOpenUserCard } from '@/components/forum/UserCard';

export function AuthorLine({
  userId,
  author,
  timestamp,
}: {
  userId: string;
  author: string;
  timestamp: string;
}) {
  const openUserCard = useOpenUserCard();

  return (
    <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
      <button
        type="button"
        onClick={() => openUserCard({ userId, name: author })}
        className="flex items-center gap-2 rounded-full font-medium text-slate-700 hover:text-pride-purple dark:text-slate-300"
      >
        <UserAvatar email={author} size="sm" />
        <span>{author}</span>
      </button>
      <span>&middot;</span>
      <Clock className="w-3 h-3" />
      <span>{timestamp}</span>
    </div>
  );
}
