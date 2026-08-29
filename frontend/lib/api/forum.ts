import { useEffect, useState } from 'react';
import useSWR from 'swr';
import { fetchWithAuth } from './client';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export type ForumMediaType = 'image' | 'video' | null;
export type ReactionValue = 'like' | 'dislike' | null;

export interface ForumPost {
  post_id: string;
  user_id: string;
  author: string;
  title: string;
  body: string;
  media_ref: string | null;
  media_type: ForumMediaType;
  created_at: string;
  updated_at: string;
  comment_count: number;
  likes: number;
  dislikes: number;
  my_reaction: ReactionValue;
}

export interface ForumComment {
  comment_id: string;
  post_id: string;
  user_id: string;
  author: string;
  body: string;
  media_ref: string | null;
  media_type: ForumMediaType;
  created_at: string;
  likes: number;
  dislikes: number;
  my_reaction: ReactionValue;
}

export interface ForumPostsResponse {
  posts: ForumPost[];
}

export interface ForumPostDetail {
  post: ForumPost;
  comments: ForumComment[];
}

// Structured forum write-path error — the moderation reason (422) or a
// rate-limit signal (429) both need to reach the UI, not just a status code.
export class ForumApiError extends Error {
  code: 'moderation_blocked' | 'moderation_unavailable' | 'rate_limited' | 'other';
  constructor(code: ForumApiError['code'], message: string) {
    super(message);
    this.code = code;
  }
}

interface ForumErrorBody {
  detail?: { code?: string; reason?: string } | string;
}

async function throwForumError(response: Response): Promise<never> {
  let data: ForumErrorBody | null = null;
  try {
    data = (await response.json()) as ForumErrorBody;
  } catch {
    // non-JSON error body — fall through to the generic message below
  }
  if (response.status === 422) {
    const reason = typeof data?.detail === 'object' ? data.detail.reason : undefined;
    throw new ForumApiError('moderation_blocked', reason || 'Blocked by moderation.');
  }
  // 503: moderation is fail-closed and could not reach the model (e.g. a GPU
  // cold start), so the write was refused WITHOUT being judged. Distinct from
  // a 422 block — the user should retry, not rewrite.
  if (response.status === 503) {
    const reason = typeof data?.detail === 'object' ? data.detail.reason : undefined;
    throw new ForumApiError(
      'moderation_unavailable',
      reason || 'Content review is still warming up — this can take a few minutes. Please try again shortly.'
    );
  }
  if (response.status === 429) {
    throw new ForumApiError('rate_limited', 'Posting too fast — please slow down.');
  }
  const message = typeof data?.detail === 'string' ? data.detail : `Request failed: ${response.status}`;
  throw new ForumApiError('other', message);
}

// SWR fetcher using authenticated requests (forum is auth-only)
const fetcher = async (url: string) => {
  const response = await fetchWithAuth(url);
  if (!response.ok) throw new Error(`API error: ${response.status}`);
  return response.json();
};

export function useForumPosts(limit = 20, offset = 0) {
  const { data, error, isLoading, mutate } = useSWR<ForumPostsResponse>(
    `${API_BASE_URL}/api/v1/forum/posts?limit=${limit}&offset=${offset}`,
    fetcher,
    { revalidateOnFocus: false }
  );
  return { posts: data?.posts, isLoading, error, refresh: mutate };
}

export function useForumPost(postId: string | null) {
  const { data, error, isLoading, mutate } = useSWR<ForumPostDetail>(
    postId ? `${API_BASE_URL}/api/v1/forum/posts/${postId}` : null,
    fetcher,
    { revalidateOnFocus: false }
  );
  return { detail: data, isLoading, error, refresh: mutate };
}

export async function createPost(title: string, body: string, file?: File | null): Promise<ForumPost> {
  const formData = new FormData();
  formData.append('title', title);
  formData.append('body', body);
  if (file) formData.append('file', file);
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/posts`, {
    method: 'POST',
    body: formData,
  });
  if (!response.ok) await throwForumError(response);
  return response.json();
}

export async function createComment(postId: string, body: string, file?: File | null): Promise<ForumComment> {
  const formData = new FormData();
  formData.append('body', body);
  if (file) formData.append('file', file);
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/posts/${postId}/comments`, {
    method: 'POST',
    body: formData,
  });
  if (!response.ok) await throwForumError(response);
  return response.json();
}

// Media streaming requires the auth header, so a plain <img src="..."> can't
// hit it directly — fetch with auth once, hand back a blob object URL.
export function useForumMediaUrl(mediaRef: string | null | undefined): string | null {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!mediaRef) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    (async () => {
      const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/media/${mediaRef}`);
      if (!response.ok || cancelled) return;
      const blob = await response.blob();
      objectUrl = URL.createObjectURL(blob);
      if (!cancelled) setUrl(objectUrl);
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [mediaRef]);

  // No mediaRef -> no media, regardless of a stale url from a previous ref.
  return mediaRef ? url : null;
}

// ── Reactions (T-C1.3, AC-C1) ───────────────────────────────────────────────

export interface ReactionCounts {
  likes: number;
  dislikes: number;
  my_reaction: ReactionValue;
}

export async function setReaction(
  targetType: 'post' | 'comment',
  targetId: string,
  reaction: ReactionValue
): Promise<ReactionCounts> {
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/reactions/${targetType}/${targetId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reaction }),
  });
  if (!response.ok) throw new Error(`Failed to set reaction: ${response.status}`);
  return response.json();
}

export interface ForumStats {
  posts: number;
  comments: number;
  likes_received: number;
  dislikes_received: number;
}

export function useMyForumStats() {
  const { data, error, isLoading } = useSWR<ForumStats>(
    `${API_BASE_URL}/api/v1/forum/reactions/my-stats`,
    fetcher,
    // Live-ish: refresh on tab focus and poll so likes/comments received by
    // others show up without a manual reload.
    { revalidateOnFocus: true, refreshInterval: 15000 }
  );
  return { stats: data, isLoading, error };
}

// ── Notifications (T-C1.5, AC-C2) ───────────────────────────────────────────

export interface NotificationPayload {
  // dm
  from?: string;
  from_id?: string;
  preview?: string;
  // reaction
  reaction?: 'like' | 'dislike';
  target_type?: 'post' | 'comment';
  target_id?: string;
  post_id?: string;
  by?: string;
}

export interface ForumNotification {
  notification_id: string;
  type: 'dm' | 'reaction';
  payload: NotificationPayload;
  read_at: string | null;
  created_at: string | null;
}

export interface NotificationsResponse {
  notifications: ForumNotification[];
  unread_count: number;
}

/**
 * Forum notifications, polled every 30s.
 *
 * `enabled` exists because this endpoint is behind FEATURE_FORUM and 404s when
 * the flag is off. UserChannelListener mounts whenever EITHER the forum or the
 * queue is on (it owns the one per-user socket for both), so in queue-only mode
 * it must not start this poll. A null SWR key disables the fetch and the
 * interval outright; `mutate` is still returned and is a no-op.
 */
export function useNotifications(enabled = true) {
  const { data, error, isLoading, mutate } = useSWR<NotificationsResponse>(
    enabled ? `${API_BASE_URL}/api/v1/forum/notifications` : null,
    fetcher,
    { revalidateOnFocus: false, refreshInterval: 30000 }
  );
  return {
    notifications: data?.notifications ?? [],
    unreadCount: data?.unread_count ?? 0,
    isLoading,
    error,
    refresh: mutate,
  };
}

export async function markNotificationsRead(): Promise<void> {
  await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/notifications/read`, { method: 'POST' });
}
