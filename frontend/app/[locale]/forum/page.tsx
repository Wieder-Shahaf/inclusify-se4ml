'use client';

import { useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { toast } from 'sonner';
import { Clock, ImagePlus, Loader2, MessageSquare, Users } from 'lucide-react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { useAuth } from '@/contexts/AuthContext';
import { ReactionButtons } from '@/components/forum/ReactionButtons';
import {
  createPost,
  useForumMediaUrl,
  useForumPosts,
  ForumApiError,
  type ForumMediaType,
  type ForumPost,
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
      toast.error(isHe ? `הפוסט נחסם: ${err.message}` : `Blocked: ${err.message}`);
      return;
    }
    if (err.code === 'rate_limited') {
      toast.error(isHe ? 'את/ה מפרסם/ת מהר מדי, נסה/י שוב בעוד רגע' : "You're posting too fast — try again shortly");
      return;
    }
  }
  toast.error(isHe ? 'אירעה שגיאה. נסו שוב.' : 'Something went wrong. Please try again.');
}

function CreatePostForm({ locale, onCreated }: { locale: string; onCreated: () => void }) {
  const isHe = locale === 'he';
  const { user } = useAuth();
  const [title, setTitle] = useState('');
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
    if (!title.trim() || !body.trim() || submitting) return;
    setSubmitting(true);
    try {
      await createPost(title.trim(), body.trim(), file);
      setTitle('');
      setBody('');
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      toast.success(isHe ? 'הפוסט פורסם!' : 'Post published!');
      onCreated();
    } catch (err) {
      forumErrorToast(err, isHe);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5 space-y-3">
      <p className="text-xs text-slate-500 dark:text-slate-400">
        {isHe ? `מפרסם/ת בתור ${user?.full_name || user?.email || ''}` : `Posting as ${user?.full_name || user?.email || ''}`}
      </p>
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
      <div className="flex items-center justify-between gap-3">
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

function PostCard({ post, locale }: { post: ForumPost; locale: string }) {
  const isHe = locale === 'he';
  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5">
      <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <Users className="w-3 h-3" />
        <span className="font-medium text-slate-700 dark:text-slate-300">{post.author}</span>
        <span>&middot;</span>
        <Clock className="w-3 h-3" />
        <span>{formatDate(post.created_at, locale)}</span>
      </div>
      <Link href={`/${locale}/forum/${post.post_id}`} className="block mt-2">
        <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 hover:text-pride-purple transition-colors">
          {post.title}
        </h2>
      </Link>
      <p className="mt-1 text-sm text-slate-600 dark:text-slate-300 whitespace-pre-wrap line-clamp-4">{post.body}</p>
      <ForumMedia mediaRef={post.media_ref} mediaType={post.media_type} />
      <div className="mt-3 flex items-center gap-4">
        <ReactionButtons
          targetType="post"
          targetId={post.post_id}
          likes={post.likes}
          dislikes={post.dislikes}
          myReaction={post.my_reaction}
          isHe={isHe}
        />
        <Link
          href={`/${locale}/forum/${post.post_id}`}
          className="inline-flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400 hover:text-pride-purple"
        >
          <MessageSquare className="w-3.5 h-3.5" />
          {post.comment_count} {isHe ? 'תגובות' : 'comments'}
        </Link>
      </div>
    </div>
  );
}

function ForumFeed() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const { posts, error, isLoading, refresh } = useForumPosts();

  return (
    <div className="flex-1 max-w-3xl mx-auto w-full px-4 py-8" dir={isHe ? 'rtl' : 'ltr'}>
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
            <PostCard key={post.post_id} post={post} locale={locale} />
          ))}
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
