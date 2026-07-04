'use client';

import { useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { toast } from 'sonner';
import { ArrowLeft, Clock, ImagePlus, Loader2, Users } from 'lucide-react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { ReactionButtons } from '@/components/forum/ReactionButtons';
import {
  createComment,
  useForumMediaUrl,
  useForumPost,
  ForumApiError,
  type ForumComment,
  type ForumMediaType,
} from '@/lib/api/forum';

const MAX_MEDIA_BYTES = 50 * 1024 * 1024;

function formatDate(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale === 'he' ? 'he-IL' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

// Media requests need the auth header, so a plain <img src="/media/..."> won't
// work — fetch with auth once and render the resulting blob object URL.
function ForumMedia({ mediaRef, mediaType }: { mediaRef: string | null; mediaType: ForumMediaType }) {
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

function forumErrorToast(err: unknown, isHe: boolean) {
  if (err instanceof ForumApiError) {
    if (err.code === 'moderation_blocked') {
      toast.error(isHe ? `התגובה נחסמה: ${err.message}` : `Blocked: ${err.message}`);
      return;
    }
    if (err.code === 'rate_limited') {
      toast.error(isHe ? 'את/ה מגיב/ה מהר מדי, נסה/י שוב בעוד רגע' : "You're commenting too fast — try again shortly");
      return;
    }
  }
  toast.error(isHe ? 'אירעה שגיאה. נסו שוב.' : 'Something went wrong. Please try again.');
}

function CommentCard({ comment, locale }: { comment: ForumComment; locale: string }) {
  const isHe = locale === 'he';
  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4">
      <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <Users className="w-3 h-3" />
        <span className="font-medium text-slate-700 dark:text-slate-300">{comment.author}</span>
        <span>&middot;</span>
        <Clock className="w-3 h-3" />
        <span>{formatDate(comment.created_at, locale)}</span>
      </div>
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

function AddCommentForm({ postId, locale, onCreated }: { postId: string; locale: string; onCreated: () => void }) {
  const isHe = locale === 'he';
  const [body, setBody] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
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
    try {
      await createComment(postId, body.trim(), file);
      setBody('');
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      onCreated();
    } catch (err) {
      forumErrorToast(err, isHe);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 space-y-3">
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
  const { detail, error, isLoading, refresh } = useForumPost(postId);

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

      <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5 mb-6">
        <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <Users className="w-3 h-3" />
          <span className="font-medium text-slate-700 dark:text-slate-300">{detail.post.author}</span>
          <span>&middot;</span>
          <Clock className="w-3 h-3" />
          <span>{formatDate(detail.post.created_at, locale)}</span>
        </div>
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
        {detail.comments.length} {isHe ? 'תגובות' : 'comments'}
      </h2>

      <div className="mb-4">
        <AddCommentForm postId={postId} locale={locale} onCreated={() => refresh()} />
      </div>

      {detail.comments.length === 0 ? (
        <p className="text-sm text-slate-500 dark:text-slate-400">
          {isHe ? 'אין עדיין תגובות. היו הראשונים להגיב!' : 'No comments yet. Be the first to reply!'}
        </p>
      ) : (
        <div className="space-y-3">
          {detail.comments.map((comment) => (
            <CommentCard key={comment.comment_id} comment={comment} locale={locale} />
          ))}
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
