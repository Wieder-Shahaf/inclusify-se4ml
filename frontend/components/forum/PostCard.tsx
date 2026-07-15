'use client';

import { useState } from 'react';
import Link from 'next/link';
import { MessageSquare, ThumbsDown, ThumbsUp } from 'lucide-react';
import { AuthorLine } from '@/components/forum/AuthorLine';
import { ForumMedia } from '@/components/forum/ForumMedia';
import { PostComments } from '@/components/forum/PostComments';
import { ReactionButtons } from '@/components/forum/ReactionButtons';
import type { ForumPost } from '@/lib/api/forum';

function formatDate(iso: string, locale: string): string {
  const d = new Date(iso);
  const datePart = d.toLocaleDateString(locale === 'he' ? 'he-IL' : 'en-US', {
    month: 'short', day: 'numeric',
  });
  const timePart = d.toLocaleTimeString(locale === 'he' ? 'he-IL' : 'en-US', {
    hour: '2-digit', minute: '2-digit', hour12: false,
  });
  return `${datePart} · ${timePart}`;
}

export function PostCard({
  post,
  locale,
  onCommentAdded,
}: {
  post: ForumPost;
  locale: string;
  onCommentAdded?: () => void;
}) {
  const isHe = locale === 'he';
  const [expanded, setExpanded] = useState(false);
  // Track live counts so the summary row above the action bar stays current
  // after the user clicks Like/Dislike (ReactionButtons reports back via onCountChange).
  const [liveLikes, setLiveLikes] = useState(post.likes);
  const [liveDislikes, setLiveDislikes] = useState(post.dislikes);

  return (
    <div className="glass rounded-xl p-5 shadow-sm">
      <AuthorLine userId={post.user_id} author={post.author} timestamp={formatDate(post.created_at, locale)} />
      <Link href={`/${locale}/forum/${post.post_id}`} className="block mt-2">
        <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 hover:text-pride-purple transition-colors">
          {post.title}
        </h2>
      </Link>
      <p className="mt-1 text-sm text-slate-600 dark:text-slate-300 whitespace-pre-wrap line-clamp-4">{post.body}</p>
      <ForumMedia mediaRef={post.media_ref} mediaType={post.media_type} />

      {/* Live count summary — shows above action buttons once any reaction exists */}
      {(liveLikes > 0 || liveDislikes > 0) && (
        <div className="mt-2 flex items-center gap-3 px-1 text-xs text-slate-400 dark:text-slate-500">
          {liveLikes > 0 && (
            <span className="inline-flex items-center gap-1">
              <ThumbsUp className="h-3 w-3 text-pride-purple" />
              {liveLikes}
            </span>
          )}
          {liveDislikes > 0 && (
            <span className="inline-flex items-center gap-1">
              <ThumbsDown className="h-3 w-3" />
              {liveDislikes}
            </span>
          )}
        </div>
      )}
      <div className="mt-2 flex items-center gap-1 border-t border-slate-200 pt-1 dark:border-slate-700">
        <ReactionButtons
          variant="spread"
          targetType="post"
          targetId={post.post_id}
          likes={post.likes}
          dislikes={post.dislikes}
          myReaction={post.my_reaction}
          isHe={isHe}
          onCountChange={(likes, dislikes) => { setLiveLikes(likes); setLiveDislikes(dislikes); }}
        />
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className={`flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg py-2 text-sm font-medium transition-colors hover:bg-slate-100 dark:hover:bg-slate-800 ${
            expanded ? 'text-pride-purple font-semibold' : 'text-slate-500 dark:text-slate-400'
          }`}
        >
          <MessageSquare className="h-4 w-4 shrink-0" />
          {isHe ? 'תגובה' : 'Comment'}{post.comment_count > 0 ? ` · ${post.comment_count}` : ''}
        </button>
      </div>

      {expanded && <PostComments postId={post.post_id} locale={locale} onCommentAdded={onCommentAdded} />}
    </div>
  );
}
