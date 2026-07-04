'use client';

import { useParams } from 'next/navigation';

// Foundation shell (FR-C9): reachable only via the capability-gated nav.
// T-C1.1 replaces this with the real post feed.
export default function ForumPage() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';

  return (
    <div className="container-px mx-auto max-w-3xl py-12" dir={isHe ? 'rtl' : 'ltr'}>
      <h1 className="text-2xl font-bold text-slate-800 dark:text-slate-100">
        {isHe ? 'פורום' : 'Forum'}
      </h1>
      <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">
        {isHe ? 'הפורום נפתח בקרוב.' : 'The forum is opening soon.'}
      </p>
    </div>
  );
}
