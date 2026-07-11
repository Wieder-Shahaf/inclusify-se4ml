'use client';

import { useForumMediaUrl, type ForumMediaType } from '@/lib/api/forum';

// Media requests need the auth header, so a plain <img src="/media/..."> won't
// work — fetch with auth once and render the resulting blob object URL.
export function ForumMedia({ mediaRef, mediaType }: { mediaRef: string | null; mediaType: ForumMediaType }) {
  const url = useForumMediaUrl(mediaRef);
  if (!mediaRef || !url) return null;
  if (mediaType === 'video') {
    return <video src={url} controls className="mt-3 max-h-96 w-full rounded-lg bg-black" />;
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element -- blob: object URL from an authenticated fetch, not eligible for next/image optimization
    <img src={url} alt="" className="mt-3 max-h-96 w-full rounded-lg object-contain bg-slate-50 dark:bg-slate-800" />
  );
}
