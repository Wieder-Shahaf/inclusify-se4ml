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
  return new Date(iso).toLocaleString(locale === 'he' ? 'he-IL' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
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
  // Live reaction totals for the aggregate summary row, kept in sync with the
  // ReactionButtons below (post.likes/dislikes is only the initial server value).
  const [reactions, setReactions] = useState({ likes: post.likes, dislikes: post.dislikes });
  return (
    <div className="glass rounded-xl p-5">
      <AuthorLine userId={post.user_id} author={post.author} timestamp={formatDate(post.created_at, locale)} />
      <Link href={`/${locale}/forum/${post.post_id}`} className="block mt-2">
        <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 hover:text-pride-purple transition-colors">
          {post.title}
        </h2>
      </Link>
      <p className="mt-1 text-sm text-slate-600 dark:text-slate-300 whitespace-pre-wrap line-clamp-4">{post.body}</p>
      <ForumMedia mediaRef={post.media_ref} mediaType={post.media_type} />

      {/* aggregate reaction summary row (kit 08:215-220) */}
      {(reactions.likes > 0 || reactions.dislikes > 0) && (
        <div className="mt-3 flex items-center gap-4 text-xs text-slate-400 dark:text-slate-500">
          {reactions.likes > 0 && (
            <span className="inline-flex items-center gap-1">
              <ThumbsUp className="h-3 w-3 text-pride-purple" />
              {reactions.likes}
            </span>
          )}
          {reactions.dislikes > 0 && (
            <span className="inline-flex items-center gap-1">
              <ThumbsDown className="h-3 w-3" />
              {reactions.dislikes}
            </span>
          )}
        </div>
      )}

      <div className="mt-3 flex items-center gap-1 border-t border-slate-200 pt-1 dark:border-slate-700">
        <ReactionButtons
          variant="spread"
          targetType="post"
          targetId={post.post_id}
          likes={post.likes}
          dislikes={post.dislikes}
          myReaction={post.my_reaction}
          isHe={isHe}
          onChange={({ likes, dislikes }) => setReactions({ likes, dislikes })}
        />
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className={`flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-sm font-medium transition-colors hover:bg-slate-100 dark:hover:bg-slate-800 ${
            expanded ? 'text-pride-purple font-semibold' : 'text-slate-500 dark:text-slate-400'
          }`}
        >
          <MessageSquare className="h-4 w-4" />
          {isHe ? 'תגובה' : 'Comment'}{post.comment_count > 0 ? ` · ${post.comment_count}` : ''}
        </button>
      </div>

      {expanded && <PostComments postId={post.post_id} locale={locale} onCommentAdded={onCommentAdded} />}
    </div>
  );
}
