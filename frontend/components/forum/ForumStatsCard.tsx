'use client';

import { useMyForumStats } from '@/lib/api/forum';
import { FileText, MessageSquare, ThumbsDown, ThumbsUp } from 'lucide-react';

// Shared between /dashboard and /profile (#51 QA sweep: the checklist expects
// forum activity stats reconciliation on Profile; only Dashboard rendered
// this card). Gate on config.forum at the call site, same as elsewhere.
export default function ForumStatsCard({ locale }: { locale: string }) {
  const isHe = locale === 'he';
  const { stats } = useMyForumStats();
  if (!stats) return null;

  const items = [
    { icon: FileText, label: isHe ? 'פוסטים' : 'Posts', value: stats.posts },
    { icon: MessageSquare, label: isHe ? 'תגובות' : 'Comments', value: stats.comments },
    { icon: ThumbsUp, label: isHe ? 'לייקים שהתקבלו' : 'Likes received', value: stats.likes_received },
    { icon: ThumbsDown, label: isHe ? 'דיסלייקים שהתקבלו' : 'Dislikes received', value: stats.dislikes_received },
  ];

  return (
    <div className="mb-6 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5">
      <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-300 mb-3">
        {isHe ? 'הפעילות שלי בפורום' : 'My forum activity'}
      </h2>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {items.map(({ icon: Icon, label, value }) => (
          <div key={label} className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3 text-center">
            <Icon className="w-4 h-4 mx-auto text-pride-purple" />
            <p className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">{value}</p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">{label}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
