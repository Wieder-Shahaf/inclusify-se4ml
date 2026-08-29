import { fetchWithAuth } from './client';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface DmMessage {
  message_id: string;
  sender_id: string;
  recipient_id: string;
  sender_name: string | null;
  body: string;
  media_ref: string | null;
  media_type: 'image' | 'video' | null;
  created_at: string | null;
  status: 'sent' | 'read';
  read_at: string | null;
}

export interface Conversation {
  counterpart_id: string;
  counterpart_name: string;
  last_message: string;
  last_media_type: 'image' | 'video' | null;
  last_sender_id: string;
  created_at: string | null;
  unread_count: number;
  online: boolean;
  /** True once the counterpart has read a message the caller sent. When true,
   *  "delete for everyone" is no longer offered (only "delete for me"). */
  other_seen: boolean;
}

export interface DirectoryUser {
  user_id: string;
  email: string;
  display_name: string;
}

export interface ThreadResponse {
  messages: DmMessage[];
  limit: number;
  offset: number;
  // Pass back as `cursor` to load the messages BEFORE this page. Null once the
  // thread has been read back to its first message.
  next_cursor: string | null;
  other_online: boolean;
}

/** Thrown by sendDm on 422 (moderation) / 429 (rate limit) / other failures. */
export class DmError extends Error {
  status: number;
  reason?: string;

  constructor(status: number, message: string, reason?: string) {
    super(message);
    this.name = 'DmError';
    this.status = status;
    this.reason = reason;
  }
}

export async function sendDm(
  recipientUserId: string,
  body: string,
  file?: File | null
): Promise<DmMessage> {
  const formData = new FormData();
  formData.append('body', body);
  if (file) formData.append('file', file);

  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/dm/${recipientUserId}`, {
    method: 'POST',
    body: formData,
  });

  if (!response.ok) {
    if (response.status === 422) {
      const data = await response.json().catch(() => null);
      throw new DmError(422, 'Message blocked by moderation', data?.detail?.reason);
    }
    // 503: fail-closed moderation could not reach the model (cold start) —
    // the message was refused without being judged. Retry, don't rewrite.
    if (response.status === 503) {
      const data = await response.json().catch(() => null);
      throw new DmError(
        503,
        'Content review unavailable',
        data?.detail?.reason ||
          'Content review is still warming up — this can take a few minutes. Please try again shortly.'
      );
    }
    if (response.status === 429) {
      throw new DmError(429, 'Rate limit exceeded');
    }
    throw new DmError(response.status, `Failed to send message: ${response.status}`);
  }

  return response.json();
}

export async function getConversations(): Promise<Conversation[]> {
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/dm/conversations`);
  if (!response.ok) throw new Error(`Failed to load conversations: ${response.status}`);
  const data = await response.json();
  return data.conversations;
}

// Without a cursor this is the newest page — the end of the conversation, which
// is where a reader wants to land. Pass next_cursor to walk BACKWARDS into
// history; the response is always oldest-to-newest within the page.
export async function getThread(
  otherUserId: string,
  limit = 50,
  cursor?: string | null
): Promise<ThreadResponse> {
  const query = cursor
    ? `limit=${limit}&cursor=${encodeURIComponent(cursor)}`
    : `limit=${limit}`;
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/forum/dm/${otherUserId}?${query}`
  );
  if (!response.ok) throw new Error(`Failed to load thread: ${response.status}`);
  return response.json();
}

// Marks inbound messages from `otherUserId` as read; the backend pushes a
// `dm_read` WS event to the original sender so their ticks flip live.
export async function markThreadRead(otherUserId: string): Promise<{ ok: boolean; read_count: number }> {
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/forum/dm/${otherUserId}/read`, {
    method: 'POST',
  });
  if (!response.ok) throw new Error(`Failed to mark thread read: ${response.status}`);
  return response.json();
}

export async function searchUsers(q: string): Promise<DirectoryUser[]> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/forum/dm/users?q=${encodeURIComponent(q)}`
  );
  if (!response.ok) throw new Error(`Failed to search users: ${response.status}`);
  const data = await response.json();
  return data.users;
}

/** Thrown when "delete for everyone" is refused because the counterpart already
 *  read the caller's messages (HTTP 409). */
export class DmDeleteSeenError extends Error {}

export async function deleteConversation(
  otherUserId: string,
  scope: 'me' | 'both' = 'me',
): Promise<{ ok: boolean; deleted: number; scope: string }> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/forum/dm/${otherUserId}/conversation?scope=${scope}`,
    { method: 'DELETE' }
  );
  if (response.status === 409) throw new DmDeleteSeenError('already seen');
  if (!response.ok) throw new Error(`Failed to delete conversation: ${response.status}`);
  return response.json();
}
