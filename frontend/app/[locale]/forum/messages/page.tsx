'use client';

import { useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import useSWR, { mutate } from 'swr';
import { toast } from 'sonner';
import { Loader2, Paperclip, Search, Send, X } from 'lucide-react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { useAuth } from '@/contexts/AuthContext';
import { useUserChannel } from '@/hooks/useUserChannel';
import { fetchWithAuth } from '@/lib/api/client';
import {
  DmError,
  getConversations,
  getThread,
  searchUsers,
  sendDm,
  type Conversation,
  type DirectoryUser,
  type DmMessage,
  type ThreadResponse,
} from '@/lib/api/dm';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const MAX_FILE_BYTES = 50 * 1024 * 1024;
const CONVERSATIONS_KEY = 'dm-conversations';
const threadKey = (userId: string) => `dm-thread:${userId}`;

// ── helpers ──────────────────────────────────────────────────────────────

function appendMessage(current: ThreadResponse | undefined, message: DmMessage): ThreadResponse {
  if (!current) return { messages: [message], limit: 50, offset: 0 };
  return { ...current, messages: [...current.messages, message] };
}

function formatTime(iso: string | null, locale: string): string {
  if (!iso) return '';
  return new Date(iso).toLocaleTimeString(locale === 'he' ? 'he-IL' : 'en-US', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

// The /forum/media endpoint requires the Authorization header, so a plain
// <img src="..."> can't hit it directly — fetch with auth, then hand the
// browser a local object URL.
function useAuthedMediaUrl(ref: string | null): string | null {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!ref) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    fetchWithAuth(`${API_BASE_URL}/api/v1/forum/media/${ref}`)
      .then((res) => (res.ok ? res.blob() : null))
      .then((blob) => {
        if (cancelled || !blob) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [ref]);

  return ref ? url : null;
}

// ── sub-components ──────────────────────────────────────────────────────────

function MessageBubble({ message, mine, locale }: { message: DmMessage; mine: boolean; locale: string }) {
  const mediaUrl = useAuthedMediaUrl(message.media_ref);
  return (
    <div className={`flex ${mine ? 'justify-end' : 'justify-start'}`}>
      <div
        className={`max-w-[75%] rounded-2xl px-4 py-2 text-sm ${
          mine
            ? 'bg-gradient-to-tr from-pride-purple to-pride-pink text-white'
            : 'bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100'
        }`}
      >
        {message.body && <p className="whitespace-pre-wrap break-words">{message.body}</p>}
        {message.media_ref && message.media_type === 'image' && mediaUrl && (
          // eslint-disable-next-line @next/next/no-img-element -- blob: URL, next/image can't optimize it
          <img src={mediaUrl} alt="" className="mt-2 max-h-64 rounded-lg" />
        )}
        {message.media_ref && message.media_type === 'video' && mediaUrl && (
          <video src={mediaUrl} controls className="mt-2 max-h-64 rounded-lg" />
        )}
        <p className={`mt-1 text-[10px] ${mine ? 'text-white/70' : 'text-slate-400 dark:text-slate-500'}`}>
          {formatTime(message.created_at, locale)}
        </p>
      </div>
    </div>
  );
}

function ConversationRow({
  conversation,
  active,
  onClick,
}: {
  conversation: Conversation;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`w-full rounded-lg px-3 py-2.5 text-start transition-colors ${
        active ? 'bg-pride-purple/10' : 'hover:bg-slate-100 dark:hover:bg-slate-800'
      }`}
    >
      <p className="truncate text-sm font-medium text-slate-800 dark:text-slate-100">
        {conversation.counterpart_name}
      </p>
      <p className="truncate text-xs text-slate-500 dark:text-slate-400">{conversation.last_message}</p>
    </button>
  );
}

// ── main page ────────────────────────────────────────────────────────────────

function MessagesContent() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const { user } = useAuth();

  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [selectedUserName, setSelectedUserName] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState('');
  const [messageBody, setMessageBody] = useState('');
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const { data: conversations } = useSWR<Conversation[]>(CONVERSATIONS_KEY, getConversations);
  const { data: thread, isLoading: threadLoading } = useSWR<ThreadResponse>(
    selectedUserId ? threadKey(selectedUserId) : null,
    () => getThread(selectedUserId as string)
  );
  const { data: searchResults } = useSWR<DirectoryUser[]>(
    searchQuery.trim() ? `dm-search:${searchQuery}` : null,
    () => searchUsers(searchQuery)
  );

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [thread?.messages.length]);

  // Real-time delivery (AC-C2): append when the active thread matches,
  // otherwise surface a toast and refresh the conversation preview.
  useUserChannel({
    dm: (msg) => {
      const message: DmMessage | undefined = msg?.message;
      if (!message) return;
      if (selectedUserId && message.sender_id === selectedUserId) {
        mutate<ThreadResponse>(threadKey(selectedUserId), (current) => appendMessage(current, message), {
          revalidate: false,
        });
      } else {
        toast.message(
          isHe ? `הודעה חדשה מ-${message.sender_name ?? 'משתמש'}` : `New message from ${message.sender_name ?? 'a user'}`,
          { description: message.body }
        );
      }
      mutate(CONVERSATIONS_KEY);
    },
  });

  function openConversation(userId: string, name: string) {
    setSelectedUserId(userId);
    setSelectedUserName(name);
    setSearchQuery('');
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0] ?? null;
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      toast.error(isHe ? 'הקובץ גדול מדי (מקסימום 50MB)' : 'File is too large (max 50MB)');
      e.target.value = '';
      return;
    }
    if (!file.type.startsWith('image/') && !file.type.startsWith('video/')) {
      toast.error(isHe ? 'ניתן לצרף רק תמונה או וידאו' : 'Only image or video attachments are allowed');
      e.target.value = '';
      return;
    }
    setAttachedFile(file);
  }

  async function handleSend() {
    if (!selectedUserId || sending) return;
    const trimmed = messageBody.trim();
    if (!trimmed && !attachedFile) return;

    const bodyToSend = trimmed || (isHe ? 'קובץ מצורף' : 'Attachment');
    setSending(true);
    try {
      const created = await sendDm(selectedUserId, bodyToSend, attachedFile);
      mutate<ThreadResponse>(threadKey(selectedUserId), (current) => appendMessage(current, created), {
        revalidate: false,
      });
      mutate(CONVERSATIONS_KEY);
      setMessageBody('');
      setAttachedFile(null);
    } catch (err) {
      if (err instanceof DmError && err.status === 422) {
        toast.error(err.reason || (isHe ? 'ההודעה נחסמה על ידי המערכת' : 'Message was blocked'));
      } else if (err instanceof DmError && err.status === 429) {
        toast.error(isHe ? 'שולחים יותר מדי הודעות, נסו שוב בעוד רגע' : 'Sending too fast — try again in a moment.');
      } else {
        toast.error(isHe ? 'שליחת ההודעה נכשלה' : 'Failed to send the message');
      }
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="container-px mx-auto flex h-[calc(100vh-5rem)] max-w-5xl flex-col py-6" dir={isHe ? 'rtl' : 'ltr'}>
      <h1 className="mb-4 shrink-0 text-2xl font-bold text-slate-800 dark:text-slate-100">
        {isHe ? 'הודעות' : 'Messages'}
      </h1>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-hidden sm:grid-cols-[280px_1fr]">
        {/* conversation list pane */}
        <div className="flex min-h-0 flex-col rounded-xl border border-slate-200 dark:border-slate-700">
          <div className="relative shrink-0 border-b border-slate-200 p-2 dark:border-slate-700">
            <Search className="absolute start-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={isHe ? 'חיפוש משתמש לצ׳אט חדש' : 'Search a user to start a chat'}
              className="w-full rounded-lg border border-slate-200 bg-transparent py-1.5 ps-9 pe-2 text-sm outline-none focus:border-pride-purple dark:border-slate-700"
            />
            {searchQuery.trim() && (
              <div className="absolute inset-x-2 top-full z-10 mt-1 max-h-56 overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-lg dark:border-slate-700 dark:bg-slate-900">
                {(searchResults ?? []).length === 0 ? (
                  <p className="p-3 text-xs text-slate-400">{isHe ? 'לא נמצאו משתמשים' : 'No users found'}</p>
                ) : (
                  searchResults!.map((u) => (
                    <button
                      key={u.user_id}
                      type="button"
                      onClick={() => openConversation(u.user_id, u.display_name)}
                      className="block w-full px-3 py-2 text-start text-sm hover:bg-slate-100 dark:hover:bg-slate-800"
                    >
                      {u.display_name}
                    </button>
                  ))
                )}
              </div>
            )}
          </div>
          <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
            {(conversations ?? []).length === 0 ? (
              <p className="p-3 text-center text-xs text-slate-400">
                {isHe ? 'אין הודעות עדיין' : 'No conversations yet'}
              </p>
            ) : (
              conversations!.map((c) => (
                <ConversationRow
                  key={c.counterpart_id}
                  conversation={c}
                  active={c.counterpart_id === selectedUserId}
                  onClick={() => openConversation(c.counterpart_id, c.counterpart_name)}
                />
              ))
            )}
          </div>
        </div>

        {/* active thread pane */}
        <div className="flex min-h-0 flex-col rounded-xl border border-slate-200 dark:border-slate-700">
          {!selectedUserId ? (
            <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
              {isHe ? 'בחרו שיחה כדי להתחיל' : 'Select a conversation to get started'}
            </div>
          ) : (
            <>
              <div className="shrink-0 border-b border-slate-200 px-4 py-3 font-semibold text-slate-800 dark:border-slate-700 dark:text-slate-100">
                {selectedUserName}
              </div>

              <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
                {threadLoading ? (
                  <div className="flex justify-center py-8">
                    <Loader2 className="h-5 w-5 animate-spin text-pride-purple" />
                  </div>
                ) : (
                  (thread?.messages ?? []).map((m) => (
                    <MessageBubble key={m.message_id} message={m} mine={m.sender_id === user?.id} locale={locale} />
                  ))
                )}
                <div ref={messagesEndRef} />
              </div>

              <div className="shrink-0 border-t border-slate-200 p-3 dark:border-slate-700">
                {attachedFile && (
                  <div className="mb-2 flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                    <span className="truncate">{attachedFile.name}</span>
                    <button type="button" onClick={() => setAttachedFile(null)} aria-label={isHe ? 'הסר קובץ' : 'Remove file'}>
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
                <div className="flex items-end gap-2">
                  <label className="btn-ghost cursor-pointer p-2" aria-label={isHe ? 'צרף קובץ' : 'Attach file'}>
                    <Paperclip className="h-4 w-4" />
                    <input type="file" accept="image/*,video/*" className="hidden" onChange={handleFileChange} />
                  </label>
                  <textarea
                    value={messageBody}
                    onChange={(e) => setMessageBody(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) {
                        e.preventDefault();
                        handleSend();
                      }
                    }}
                    rows={1}
                    maxLength={5000}
                    placeholder={isHe ? 'כתבו הודעה...' : 'Write a message...'}
                    className="flex-1 resize-none rounded-lg border border-slate-200 bg-transparent px-3 py-2 text-sm outline-none focus:border-pride-purple dark:border-slate-700"
                  />
                  <button
                    type="button"
                    onClick={handleSend}
                    disabled={sending || (!messageBody.trim() && !attachedFile)}
                    className="btn-primary p-2"
                    aria-label={isHe ? 'שלח' : 'Send'}
                  >
                    {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function MessagesPage() {
  return (
    <AuthGuard>
      <MessagesContent />
    </AuthGuard>
  );
}
