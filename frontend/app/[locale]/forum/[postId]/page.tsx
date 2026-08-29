'use client';

import { useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { toast } from 'sonner';
import { ArrowLeft, ImagePlus, Loader2 } from 'lucide-react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { AuthorLine } from '@/components/forum/AuthorLine';
import { CommentCard } from '@/components/forum/CommentCard';
import { ForumMedia } from '@/components/forum/ForumMedia';
import { ModerationStatus } from '@/components/forum/ModerationStatus';
import { ReactionButtons } from '@/components/forum/ReactionButtons';
import {
  createComment,
  usePostComments,
  ForumApiError,
} from '@/lib/api/forum';

const MAX_MEDIA_BYTES = 50 * 1024 * 1024;

function formatDate(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale === 'he' ? 'he-IL' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function AddCommentForm({ postId, locale, onCreated }: { postId: string; locale: string; onCreated: () => void }) {
  const isHe = locale === 'he';
  const [body, setBody] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [blockedReason, setBlockedReason] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = e.target.files?.[0] ?? null;
    if (picked && picked.size > MAX_MEDIA_BYTES) {
      toast.error(isHe ? 'הקובץ גדול מדי (מקסימום 50MB)' : 'File too large (50MB max)');
      e.target.value = '';
      setFile(null);
      return;
    }
    setFile(picked);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!body.trim() || submitting) return;
    setSubmitting(true);
    setBlockedReason(null);
    try {
      await createComment(postId, body.trim(), file);
      setBody('');
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      onCreated();
    } catch (err) {
      if (
        err instanceof ForumApiError &&
        (err.code === 'moderation_blocked' || err.code === 'moderation_unavailable')
      ) {
        setBlockedReason(err.message);
      } else if (err instanceof ForumApiError && err.code === 'rate_limited') {
        toast.error(isHe ? 'את/ה מגיב/ה מהר מדי, נסה/י שוב בעוד רגע' : "You're commenting too fast — try again shortly");
      } else {
        toast.error(isHe ? 'אירעה שגיאה. נסו שוב.' : 'Something went wrong. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3">
      <ModerationStatus checking={submitting} blockedReason={blockedReason} isHe={isHe} />
      <textarea
        value={body}
        onChange={(e) => setBody(e.target.value)}
        maxLength={5000}
        rows={2}
        placeholder={isHe ? 'הוסף תגובה...' : 'Add a comment...'}
        className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-pride-purple resize-y"
      />
      <div className="flex items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 cursor-pointer">
          <ImagePlus className="w-4 h-4" />
          <span>{file ? file.name : isHe ? 'הוסף מדיה (רשות)' : 'Add media (optional)'}</span>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*,video/*"
            onChange={handleFileChange}
            className="hidden"
          />
        </label>
        <button type="submit" disabled={submitting || !body.trim()} className="btn-primary disabled:opacity-50 disabled:cursor-not-allowed">
          {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : isHe ? 'שליחה' : 'Comment'}
        </button>
      </div>
    </form>
  );
}

function PostDetail() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const postId = (params?.postId as string) ?? '';
  const { detail, comments, error, isLoading, hasMoreComments, loadingMore, loadMoreComments, refresh } =
    usePostComments(postId);

  if (isLoading) {
    return (
      <div className="flex-1 flex items-center justify-center py-20">
        <Loader2 className="w-8 h-8 animate-spin text-pride-purple" />
      </div>
    );
  }

  const notFound = error instanceof Error && error.message.includes('404');

  if (error) {
    return (
      <div className="flex-1 flex items-center justify-center py-20 text-center">
        <p className="text-red-500 font-medium">
          {notFound
            ? isHe ? 'הפוסט לא נמצא.' : 'Post not found.'
            : isHe ? 'לא ניתן לטעון את הפוסט. נסו שוב.' : 'Could not load the post. Please try again.'}
        </p>
      </div>
    );
  }

  if (!detail) return null;

  return (
    <div className="flex-1 max-w-3xl mx-auto w-full px-4 py-8" dir={isHe ? 'rtl' : 'ltr'}>
      <Link
        href={`/${locale}/forum`}
        className="inline-flex items-center gap-1 text-sm text-slate-500 dark:text-slate-400 hover:text-pride-purple mb-4"
      >
        <ArrowLeft className={`w-4 h-4 ${isHe ? 'rotate-180' : ''}`} />
        {isHe ? 'חזרה לפורום' : 'Back to forum'}
      </Link>

      <div className="glass rounded-xl p-5 mb-6">
        <AuthorLine
          userId={detail.post.user_id}
          author={detail.post.author}
          timestamp={formatDate(detail.post.created_at, locale)}
        />
        <h1 className="mt-2 text-2xl font-bold text-slate-900 dark:text-slate-100">{detail.post.title}</h1>
        <p className="mt-2 text-sm text-slate-700 dark:text-slate-200 whitespace-pre-wrap">{detail.post.body}</p>
        <ForumMedia mediaRef={detail.post.media_ref} mediaType={detail.post.media_type} />
        <div className="mt-3">
          <ReactionButtons
            targetType="post"
            targetId={detail.post.post_id}
            likes={detail.post.likes}
            dislikes={detail.post.dislikes}
            myReaction={detail.post.my_reaction}
            isHe={isHe}
          />
        </div>
      </div>

      <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 mb-3">
        {/* The post's own COUNT(*), not comments.length — comments are paged, so
            the number loaded is not the number that exist. */}
        {detail.post.comment_count} {isHe ? 'תגובות' : 'comments'}
      </h2>

      <div className="mb-4">
        <AddCommentForm postId={postId} locale={locale} onCreated={() => refresh()} />
      </div>

      {comments.length === 0 ? (
        <p className="text-sm text-slate-500 dark:text-slate-400">
          {isHe ? 'אין עדיין תגובות. היו הראשונים להגיב!' : 'No comments yet. Be the first to reply!'}
        </p>
      ) : (
        <div className="space-y-3">
          {comments.map((comment) => (
            <CommentCard key={comment.comment_id} comment={comment} locale={locale} />
          ))}
          {hasMoreComments && (
            <button
              type="button"
              onClick={loadMoreComments}
              disabled={loadingMore}
              className="w-full rounded-lg border border-slate-200 py-2 text-sm font-medium text-slate-600 transition hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
            >
              {loadingMore
                ? (isHe ? 'טוען…' : 'Loading…')
                : (isHe ? 'טען עוד תגובות' : 'Load more comments')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export default function ForumPostPage() {
  return (
    <AuthGuard>
      <PostDetail />
    </AuthGuard>
  );
}
