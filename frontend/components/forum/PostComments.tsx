'use client';

import { useRef, useState } from 'react';
import { toast } from 'sonner';
import { ImagePlus, Loader2, Send, X } from 'lucide-react';
import { CommentCard } from '@/components/forum/CommentCard';
import { ModerationStatus } from '@/components/forum/ModerationStatus';
import { createComment, usePostComments, ForumApiError } from '@/lib/api/forum';

const MAX_MEDIA_BYTES = 50 * 1024 * 1024;

// Inline comment section shown under a feed PostCard when expanded (kit 08).
// Loads the post's comments on demand (SWR key is null until expanded) and
// offers a pill-shaped composer with Enter-to-send + image/video attach.
// The full detail page (/forum/[postId]) keeps working independently.
export function PostComments({
  postId,
  locale,
  onCommentAdded,
}: {
  postId: string;
  locale: string;
  onCommentAdded?: () => void;
}) {
  const isHe = locale === 'he';
  const { comments, isLoading, hasMoreComments, loadingMore, loadMoreComments, refresh } =
    usePostComments(postId);
  const [body, setBody] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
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

  async function submit() {
    if ((!body.trim() && !file) || checking) return;
    setChecking(true);
    setBlockedReason(null);
    try {
      await createComment(postId, body.trim() || (isHe ? 'קובץ מצורף' : 'Attachment'), file);
      setBody('');
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await refresh();
      onCommentAdded?.();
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
      setChecking(false);
    }
  }

  return (
    <div className="mt-3 border-t border-slate-200 pt-3 dark:border-slate-700">
      {isLoading ? (
        <div className="flex justify-center py-4">
          <Loader2 className="h-5 w-5 animate-spin text-pride-purple" />
        </div>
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
              className="w-full rounded-lg border border-slate-200 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
            >
              {loadingMore
                ? (isHe ? 'טוען…' : 'Loading…')
                : (isHe ? 'טען עוד תגובות' : 'Load more comments')}
            </button>
          )}
        </div>
      )}

      <div className="mt-3 space-y-2">
        <ModerationStatus checking={checking} blockedReason={blockedReason} isHe={isHe} />
        {file && (
          <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
            <span className="max-w-[180px] truncate">{file.name}</span>
            <button
              type="button"
              onClick={() => {
                setFile(null);
                if (fileInputRef.current) fileInputRef.current.value = '';
              }}
              aria-label={isHe ? 'הסר קובץ' : 'Remove file'}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
        <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white py-1 pe-2 ps-4 dark:border-slate-700 dark:bg-slate-900">
          <input
            value={body}
            onChange={(e) => setBody(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            maxLength={5000}
            placeholder={isHe ? 'כתוב תגובה...' : 'Write a comment...'}
            className="flex-1 bg-transparent text-sm text-slate-900 outline-none dark:text-slate-100"
          />
          <label className="cursor-pointer p-1 text-slate-400 hover:text-pride-purple" aria-label={isHe ? 'צרף מדיה' : 'Attach media'}>
            <ImagePlus className="h-4 w-4" />
            <input ref={fileInputRef} type="file" accept="image/*,video/*" className="hidden" onChange={handleFileChange} />
          </label>
          <button
            type="button"
            onClick={submit}
            disabled={checking || (!body.trim() && !file)}
            className="p-1 text-pride-purple disabled:opacity-40"
            aria-label={isHe ? 'שלח' : 'Send'}
          >
            {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          </button>
        </div>
      </div>
    </div>
  );
}
