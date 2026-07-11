'use client';

import { AuthorLine } from '@/components/forum/AuthorLine';
import { ForumMedia } from '@/components/forum/ForumMedia';
import { ReactionButtons } from '@/components/forum/ReactionButtons';
import type { ForumComment } from '@/lib/api/forum';

function formatDate(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale === 'he' ? 'he-IL' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

export function CommentCard({ comment, locale }: { comment: ForumComment; locale: string }) {
  const isHe = locale === 'he';
  return (
    <div className="glass rounded-xl p-4">
      <AuthorLine userId={comment.user_id} author={comment.author} timestamp={formatDate(comment.created_at, locale)} />
      <p className="mt-1 text-sm text-slate-700 dark:text-slate-200 whitespace-pre-wrap">{comment.body}</p>
      <ForumMedia mediaRef={comment.media_ref} mediaType={comment.media_type} />
      <div className="mt-2">
        <ReactionButtons
          targetType="comment"
          targetId={comment.comment_id}
          likes={comment.likes}
          dislikes={comment.dislikes}
          myReaction={comment.my_reaction}
          isHe={isHe}
        />
      </div>
    </div>
  );
}
