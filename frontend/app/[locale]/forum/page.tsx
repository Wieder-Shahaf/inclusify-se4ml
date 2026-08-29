'use client';

import { useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import { toast } from 'sonner';
import { ImagePlus, Loader2 } from 'lucide-react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { UserAvatar } from '@/components/auth/UserAvatar';
import { useAuth } from '@/contexts/AuthContext';
import { PostCard } from '@/components/forum/PostCard';
import { ModerationStatus } from '@/components/forum/ModerationStatus';
import {
  createPost,
  useForumPosts,
  ForumApiError,
} from '@/lib/api/forum';

const MAX_MEDIA_BYTES = 50 * 1024 * 1024;

function CreatePostForm({ locale, onCreated }: { locale: string; onCreated: () => void }) {
  const isHe = locale === 'he';
  const { user } = useAuth();
  const [title, setTitle] = useState('');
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
    if (!title.trim() || !body.trim() || submitting) return;
    setSubmitting(true);
    setBlockedReason(null);
    try {
      await createPost(title.trim(), body.trim(), file);
      setTitle('');
      setBody('');
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      toast.success(isHe ? 'הפוסט פורסם!' : 'Post published!');
      onCreated();
    } catch (err) {
      if (
        err instanceof ForumApiError &&
        (err.code === 'moderation_blocked' || err.code === 'moderation_unavailable')
      ) {
        setBlockedReason(err.message);
      } else if (err instanceof ForumApiError && err.code === 'rate_limited') {
        toast.error(isHe ? 'את/ה מפרסם/ת מהר מדי, נסה/י שוב בעוד רגע' : "You're posting too fast — try again shortly");
      } else {
        toast.error(isHe ? 'אירעה שגיאה. נסו שוב.' : 'Something went wrong. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="glass rounded-xl p-5 shadow-sm space-y-3">
      <p className="text-xs text-slate-500 dark:text-slate-400">
        {isHe ? `מפרסם/ת בתור ${user?.full_name || user?.email || ''}` : `Posting as ${user?.full_name || user?.email || ''}`}
      </p>
      <div className="flex gap-3">
        <div className="shrink-0 pt-0.5">
          <UserAvatar email={user?.email ?? ''} size="md" />
        </div>
        <div className="flex flex-1 flex-col gap-2">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={200}
            placeholder={isHe ? 'כותרת' : 'Title'}
            className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-pride-purple"
          />
          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            maxLength={10000}
            rows={3}
            placeholder={isHe ? 'מה תרצו לשתף?' : "What's on your mind?"}
            className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-pride-purple resize-y"
          />
        </div>
      </div>
      <ModerationStatus checking={submitting} blockedReason={blockedReason} isHe={isHe} />
      <div className="flex items-center justify-between gap-3 border-t border-slate-200 dark:border-slate-700 pt-3">
        <label className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 cursor-pointer">
          <ImagePlus className="w-4 h-4" />
          <span>{file ? file.name : isHe ? 'הוסף תמונה/וידאו (רשות)' : 'Add image/video (optional)'}</span>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*,video/*"
            onChange={handleFileChange}
            className="hidden"
          />
        </label>
        <button type="submit" disabled={submitting || !title.trim() || !body.trim()} className="btn-primary disabled:opacity-50 disabled:cursor-not-allowed">
          {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : isHe ? 'פרסום' : 'Post'}
        </button>
      </div>
    </form>
  );
}

function ForumFeed() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const { posts, error, isLoading, isLoadingMore, hasMore, loadMore, refresh } =
    useForumPosts();

  return (
    <div className="flex-1 max-w-7xl mx-auto w-full py-8" dir={isHe ? 'rtl' : 'ltr'}>
      <div className="mb-6">
        <h1 className="text-3xl font-bold text-slate-900 dark:text-slate-100">{isHe ? 'פורום' : 'Forum'}</h1>
        <p className="mt-1 text-slate-500 dark:text-slate-400 text-sm">
          {isHe ? 'שיחה קהילתית על שפה מכילה' : 'Community discussion about inclusive language'}
        </p>
      </div>

      <div className="mb-6">
        <CreatePostForm locale={locale} onCreated={() => refresh()} />
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <Loader2 className="w-8 h-8 animate-spin text-pride-purple" />
        </div>
      ) : error ? (
        <p className="text-center text-red-500 font-medium py-16">
          {isHe ? 'לא ניתן לטעון את הפורום. נסו שוב.' : 'Could not load the forum. Please try again.'}
        </p>
      ) : !posts || posts.length === 0 ? (
        <p className="text-center text-slate-500 dark:text-slate-400 py-16">
          {isHe ? 'עדיין אין פוסטים. היו הראשונים לפרסם!' : 'No posts yet. Be the first to share something!'}
        </p>
      ) : (
        <div className="space-y-4">
          {posts.map((post) => (
            <PostCard key={post.post_id} post={post} locale={locale} onCommentAdded={() => refresh()} />
          ))}

          {/* The feed used to stop dead at 20 posts with nothing to say so.
              hasMore comes from the server's next_cursor, so this button is
              shown when older posts exist and never when they don't. */}
          {hasMore ? (
            <div className="flex justify-center pt-2">
              <button
                type="button"
                onClick={loadMore}
                disabled={isLoadingMore}
                className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                {isLoadingMore ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    {isHe ? 'טוען…' : 'Loading…'}
                  </>
                ) : (
                  isHe ? 'טען עוד פוסטים' : 'Load more posts'
                )}
              </button>
            </div>
          ) : (
            <p className="pt-2 text-center text-sm text-slate-400 dark:text-slate-500">
              {isHe ? 'הגעתם לסוף' : "You've reached the end"}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export default function ForumPage() {
  return (
    <AuthGuard>
      <ForumFeed />
    </AuthGuard>
  );
}
