'use client';

import { Fragment, useEffect, useRef, useState } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import useSWR, { mutate } from 'swr';
import { toast } from 'sonner';
import {
  ArrowLeft,
  Check,
  CheckCheck,
  Image as ImageIcon,
  Loader2,
  MessageCircle,
  Paperclip,
  Search,
  Send,
  Smile,
  Trash2,
  X,
} from 'lucide-react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { UserAvatar } from '@/components/auth/UserAvatar';
import DeleteConversationDialog from '@/components/forum/DeleteConversationDialog';
import { ModerationStatus } from '@/components/forum/ModerationStatus';
import { useOpenUserCard } from '@/components/forum/UserCard';
import { useAuth } from '@/contexts/AuthContext';
import { useUserChannel } from '@/hooks/useUserChannel';
import { fetchWithAuth } from '@/lib/api/client';
import {
  DmError,
  DmDeleteSeenError,
  deleteConversation,
  getConversations,
  getThread,
  markThreadRead,
  searchUsers,
  sendDm,
  type Conversation,
  type DirectoryUser,
  type DmMessage,
  type ThreadResponse,
} from '@/lib/api/dm';

// Emoji quick-picker set (kit 09) — includes the pride flag.
const EMOJI_SET = ['😀','😂','😍','🥰','😎','🤔','😢','😮','🙌','👍','👋','🙏','💪','🎉','🔥','✨','❤️','🏳️‍🌈','🌈','🌟','📚','🎯','✅','💡'];

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const MAX_FILE_BYTES = 50 * 1024 * 1024;
const CONVERSATIONS_KEY = 'dm-conversations';
const threadKey = (userId: string) => `dm-thread:${userId}`;

// ── helpers ──────────────────────────────────────────────────────────────

function appendMessage(current: ThreadResponse | undefined, message: DmMessage): ThreadResponse {
  // No thread loaded yet: this message is the whole thread, so there is no
  // history behind it to page back to.
  if (!current) {
    return { messages: [message], limit: 50, offset: 0, next_cursor: null, other_online: false };
  }
  return { ...current, messages: [...current.messages, message] };
}

// Read receipt ticks on the current user's own bubbles (kit 09): a single
// check when sent, a brand-colored double check once the recipient has read.
function ReadTicks({ status }: { status: DmMessage['status'] }) {
  if (status === 'read') return <CheckCheck className="h-3.5 w-3.5 text-sky-300" />;
  return <Check className="h-3.5 w-3.5 text-white/70" />;
}

function formatTime(iso: string | null, locale: string): string {
  if (!iso) return '';
  return new Date(iso).toLocaleTimeString(locale === 'he' ? 'he-IL' : 'en-US', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

function dayLabel(iso: string | null, locale: string): string {
  if (!iso) return '';
  return new Date(iso).toLocaleDateString(locale === 'he' ? 'he-IL' : 'en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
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
        <div
          className={`mt-1 flex items-center justify-end gap-1 text-[10px] ${
            mine ? 'text-white/70' : 'text-slate-400 dark:text-slate-500'
          }`}
        >
          <span>{formatTime(message.created_at, locale)}</span>
          {mine && <ReadTicks status={message.status ?? 'sent'} />}
        </div>
      </div>
    </div>
  );
}

function ConversationRow({
  conversation,
  active,
  deleting,
  onClick,
  onDelete,
}: {
  conversation: Conversation;
  active: boolean;
  deleting: boolean;
  onClick: () => void;
  onDelete: () => void;
}) {
  const unread = conversation.unread_count > 0;
  return (
    <div className={`group relative ${deleting ? 'pointer-events-none opacity-50' : ''}`}>
      <button
        type="button"
        onClick={onClick}
        className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 pe-10 text-start transition-colors ${
          active ? 'bg-pride-purple/10' : 'hover:bg-slate-100 dark:hover:bg-slate-800'
        }`}
      >
        <span className="relative shrink-0">
          <UserAvatar email={conversation.counterpart_name} size="md" />
          {conversation.online && (
            <span className="absolute -end-0.5 -bottom-0.5 h-3 w-3 rounded-full border-2 border-white bg-green-500 dark:border-slate-900" />
          )}
        </span>
        <span className="min-w-0 flex-1">
          <span
            className={`block truncate text-sm text-slate-800 dark:text-slate-100 ${
              unread ? 'font-bold' : 'font-medium'
            }`}
          >
            {conversation.counterpart_name}
          </span>
          <span
            className={`block truncate text-xs ${
              unread ? 'font-semibold text-slate-700 dark:text-slate-200' : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            {conversation.last_message}
          </span>
        </span>
        {unread && (
          <span className="ms-auto flex shrink-0 items-center gap-1.5">
            <span className="min-w-[18px] rounded-full bg-pride-purple px-1.5 py-0.5 text-center text-[10px] font-bold text-white">
              {conversation.unread_count}
            </span>
            <span className="h-2 w-2 rounded-full bg-pride-purple" />
          </span>
        )}
      </button>
      {/* delete button — visible on hover */}
      <button
        type="button"
        onClick={(e) => { e.stopPropagation(); onDelete(); }}
        disabled={deleting}
        title="Delete conversation"
        className="absolute end-1.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 opacity-0 transition-opacity hover:text-red-500 group-hover:opacity-100 focus:opacity-100"
        aria-label="Delete conversation"
      >
        {deleting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
      </button>
    </div>
  );
}

// ── main page ────────────────────────────────────────────────────────────────

function MessagesContent() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const { user } = useAuth();
  const searchParams = useSearchParams();
  const router = useRouter();
  const openUserCard = useOpenUserCard();

  // Deep-linked from a UserCard's "Send message" (?to=<user_id>&name=<name>).
  const [selectedUserId, setSelectedUserId] = useState<string | null>(() => searchParams.get('to'));
  const [selectedUserName, setSelectedUserName] = useState<string>(() => searchParams.get('name') ?? '');
  const [searchQuery, setSearchQuery] = useState('');
  const [messageBody, setMessageBody] = useState('');
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [blockedReason, setBlockedReason] = useState<string | null>(null);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [attachOpen, setAttachOpen] = useState(false);
  // Older pages walked backwards from the newest page SWR holds. Kept out of
  // the SWR cache on purpose: revalidating the thread must not silently discard
  // history the reader already pulled in.
  const [older, setOlder] = useState<DmMessage[]>([]);
  const [olderCursor, setOlderCursor] = useState<string | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const draftInputRef = useRef<HTMLTextAreaElement>(null);
  const mediaInputRef = useRef<HTMLInputElement>(null);
  const markedRef = useRef<Set<string>>(new Set());

  const { data: conversations } = useSWR<Conversation[]>(CONVERSATIONS_KEY, getConversations);
  const { data: thread, isLoading: threadLoading } = useSWR<ThreadResponse>(
    selectedUserId ? threadKey(selectedUserId) : null,
    () => getThread(selectedUserId as string)
  );
  const { data: searchResults } = useSWR<DirectoryUser[]>(
    searchQuery.trim() ? `dm-search:${searchQuery}` : null,
    () => searchUsers(searchQuery)
  );

  // Switching threads starts history over.
  useEffect(() => {
    setOlder([]);
    setOlderCursor(null);
  }, [selectedUserId]);

  const messages = older.length ? [...older, ...(thread?.messages ?? [])] : thread?.messages ?? [];
  // The newest page's cursor until the reader pages back, then the oldest one.
  const historyCursor = older.length ? olderCursor : thread?.next_cursor ?? null;

  // Keyed on the LAST message, not the count: prepending older messages also
  // grows the count, and scrolling to the bottom because the reader asked to
  // see history is precisely wrong.
  const newestId = thread?.messages?.[thread.messages.length - 1]?.message_id;
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [newestId]);

  const loadOlder = async () => {
    if (!selectedUserId || !historyCursor || loadingOlder) return;
    setLoadingOlder(true);
    const el = scrollRef.current;
    const heightBefore = el?.scrollHeight ?? 0;
    try {
      const res = await getThread(selectedUserId, 50, historyCursor);
      setOlder((prev) => [...res.messages, ...prev]);
      setOlderCursor(res.next_cursor);
      // Prepending pushes the content the reader was looking at down by exactly
      // the height that was added, while scrollTop stays put — so without this
      // the view jumps. Restore the delta after paint.
      requestAnimationFrame(() => {
        if (el) el.scrollTop += el.scrollHeight - heightBefore;
      });
    } catch {
      toast.error(isHe ? 'לא ניתן לטעון הודעות ישנות' : 'Could not load older messages');
    } finally {
      setLoadingOlder(false);
    }
  };

  // Mark inbound messages read once per thread open (kit 09): clears the
  // unread badge and triggers the backend `dm_read` push to the sender.
  useEffect(() => {
    if (!selectedUserId || markedRef.current.has(selectedUserId)) return;
    markedRef.current.add(selectedUserId);
    markThreadRead(selectedUserId)
      .then(() => mutate(CONVERSATIONS_KEY))
      .catch(() => markedRef.current.delete(selectedUserId));
  }, [selectedUserId]);

  // Real-time delivery (AC-C2): append when the active thread matches,
  // otherwise surface a toast and refresh the conversation preview.
  // dm_read (NEW): the recipient read my messages — flip my ticks to read.
  useUserChannel({
    dm: (msg) => {
      const message: DmMessage | undefined = msg?.message;
      if (!message) return;
      // Live-append to the open thread; the single popup for any incoming DM is
      // owned by NotificationBell (via the 'notification' event) so we never
      // toast here — that was the source of the duplicate popups.
      if (selectedUserId && message.sender_id === selectedUserId) {
        mutate<ThreadResponse>(threadKey(selectedUserId), (current) => appendMessage(current, message), {
          revalidate: false,
        });
      }
      mutate(CONVERSATIONS_KEY);
    },
    dm_read: (msg) => {
      const readerId: string | undefined = msg?.reader_id;
      if (!readerId) return;
      mutate<ThreadResponse>(
        threadKey(readerId),
        (current) =>
          current
            ? {
                ...current,
                messages: current.messages.map((m) =>
                  m.sender_id === user?.id ? { ...m, status: 'read' as const } : m
                ),
              }
            : current,
        { revalidate: false }
      );
    },
    // The other party deleted the whole thread for everyone — drop it from our
    // list and close it if we had it open.
    dm_deleted: (msg) => {
      const otherId: string | undefined = msg?.other_user_id;
      mutate(CONVERSATIONS_KEY);
      if (otherId && selectedUserId === otherId) {
        setSelectedUserId(null);
        mutate(threadKey(otherId));
      }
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
    setBlockedReason(null);
    try {
      const created = await sendDm(selectedUserId, bodyToSend, attachedFile);
      mutate<ThreadResponse>(threadKey(selectedUserId), (current) => appendMessage(current, created), {
        revalidate: false,
      });
      mutate(CONVERSATIONS_KEY);
      setMessageBody('');
      setAttachedFile(null);
    } catch (err) {
      if (err instanceof DmError && (err.status === 422 || err.status === 503)) {
        setBlockedReason(err.reason || (isHe ? 'ההודעה נחסמה על ידי המערכת' : 'Message was blocked by content review'));
      } else if (err instanceof DmError && err.status === 429) {
        toast.error(isHe ? 'שולחים יותר מדי הודעות, נסו שוב בעוד רגע' : 'Sending too fast — try again in a moment.');
      } else {
        toast.error(isHe ? 'שליחת ההודעה נכשלה' : 'Failed to send the message');
      }
    } finally {
      setSending(false);
    }
  }

  function addEmoji(emoji: string) {
    setMessageBody((d) => d + emoji);
    setEmojiOpen(false);
    draftInputRef.current?.focus();
  }

  const [deletingId, setDeletingId] = useState<string | null>(null);
  // The conversation the delete dialog is currently open for (null = closed).
  const [deleteTarget, setDeleteTarget] = useState<Conversation | null>(null);

  async function performDelete(scope: 'me' | 'both') {
    if (!deleteTarget) return;
    const { counterpart_id: id, counterpart_name: name } = deleteTarget;
    setDeletingId(id);
    try {
      await deleteConversation(id, scope);
      await mutate(CONVERSATIONS_KEY);
      if (selectedUserId === id) setSelectedUserId(null);
      setDeleteTarget(null);
      toast.success(isHe ? 'השיחה נמחקה' : 'Conversation deleted');
    } catch (e) {
      if (e instanceof DmDeleteSeenError) {
        // Race: the other side read it after the dialog opened. Refresh so the
        // "delete for everyone" option disappears, and tell the user why.
        await mutate(CONVERSATIONS_KEY);
        setDeleteTarget(null);
        toast.error(isHe
          ? `לא ניתן למחוק עבור כולם — ${name} כבר צפה בהודעות`
          : `Can't delete for everyone — ${name} has already seen the messages`);
      } else {
        toast.error(isHe ? 'מחיקת השיחה נכשלה' : 'Failed to delete conversation');
      }
    } finally {
      setDeletingId(null);
    }
  }

  // Rich empty state (kit 09) — only when nothing is selected, so the
  // UserCard→DM deep-link still opens a fresh composable thread.
  if (conversations && conversations.length === 0 && !selectedUserId) {
    return <EmptyMessages isHe={isHe} onGoToForum={() => router.push(`/${locale}/forum`)} />;
  }

  return (
    <div className="mx-auto flex h-[calc(100vh-5rem)] w-full max-w-7xl flex-col py-6" dir={isHe ? 'rtl' : 'ltr'}>
      <h1 className="mb-4 shrink-0 text-2xl font-bold text-slate-800 dark:text-slate-100">
        {isHe ? 'הודעות' : 'Messages'}
      </h1>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-hidden sm:grid-cols-[280px_1fr]">
        {/* conversation list pane — hidden on mobile once a thread is open */}
        <div
          className={`glass min-h-0 flex-col rounded-xl ${
            selectedUserId ? 'hidden sm:flex' : 'flex'
          }`}
        >
          <div className="relative shrink-0 border-b border-slate-200 p-2 dark:border-slate-700">
            <Search className="absolute start-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={isHe ? 'חיפוש משתמש לצ׳אט חדש' : 'Search a user to start a chat'}
              className="w-full rounded-lg border border-slate-200 bg-transparent py-1.5 ps-9 pe-2 text-sm text-slate-900 outline-none placeholder:text-slate-400 focus:border-pride-purple dark:border-slate-700 dark:text-slate-100 dark:placeholder:text-slate-500"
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
                  deleting={deletingId === c.counterpart_id}
                  onClick={() => openConversation(c.counterpart_id, c.counterpart_name)}
                  onDelete={() => setDeleteTarget(c)}
                />
              ))
            )}
          </div>
        </div>

        {/* active thread pane — the only pane shown on mobile once a thread is open */}
        <div
          className={`glass min-h-0 flex-col rounded-xl ${
            selectedUserId ? 'flex' : 'hidden sm:flex'
          }`}
        >
          {!selectedUserId ? (
            <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
              {isHe ? 'בחרו שיחה כדי להתחיל' : 'Select a conversation to get started'}
            </div>
          ) : (
            <>
              <div className="flex shrink-0 items-center gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-700">
                <button
                  type="button"
                  onClick={() => setSelectedUserId(null)}
                  className="btn-ghost -ms-2 p-1.5 sm:hidden"
                  aria-label={isHe ? 'חזרה לרשימת השיחות' : 'Back to conversations'}
                >
                  <ArrowLeft className={`h-4 w-4 ${isHe ? 'rotate-180' : ''}`} />
                </button>
                <button
                  type="button"
                  onClick={() => selectedUserId && openUserCard({ userId: selectedUserId, name: selectedUserName })}
                  className="flex items-center gap-2 text-start text-slate-800 hover:text-pride-purple dark:text-slate-100"
                >
                  <span className="relative">
                    <UserAvatar email={selectedUserName} size="sm" />
                    {thread?.other_online && (
                      <span className="absolute -end-0.5 -bottom-0.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-green-500 dark:border-slate-900" />
                    )}
                  </span>
                  <span className="leading-tight">
                    <span className="block font-semibold">{selectedUserName}</span>
                    {thread?.other_online && (
                      <span className="flex items-center gap-1 text-[10px] font-normal text-green-600 dark:text-green-400">
                        <span className="h-1.5 w-1.5 rounded-full bg-green-500" />
                        {isHe ? 'מחובר/ת עכשיו' : 'Active now'}
                      </span>
                    )}
                  </span>
                </button>
              </div>

              <div ref={scrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
                {threadLoading ? (
                  <div className="flex justify-center py-8">
                    <Loader2 className="h-5 w-5 animate-spin text-pride-purple" />
                  </div>
                ) : (
                  <>
                  {historyCursor && (
                    <div className="flex justify-center pb-1">
                      <button
                        type="button"
                        onClick={loadOlder}
                        disabled={loadingOlder}
                        className="rounded-full border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                      >
                        {loadingOlder
                          ? (isHe ? 'טוען…' : 'Loading…')
                          : (isHe ? 'טען הודעות קודמות' : 'Load older messages')}
                      </button>
                    </div>
                  )}
                  {messages.map((m, i, arr) => {
                    const label = dayLabel(m.created_at, locale);
                    const prevLabel = i > 0 ? dayLabel(arr[i - 1].created_at, locale) : null;
                    return (
                      <Fragment key={m.message_id}>
                        {label !== prevLabel && (
                          <div className="flex justify-center">
                            <span className="rounded-full bg-slate-100 px-3 py-1 text-[11px] font-medium text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                              {label}
                            </span>
                          </div>
                        )}
                        <MessageBubble message={m} mine={m.sender_id === user?.id} locale={locale} />
                      </Fragment>
                    );
                  })}
                  </>
                )}
                <div ref={messagesEndRef} />
              </div>

              <div className="shrink-0 space-y-2 border-t border-slate-200 p-3 dark:border-slate-700">
                <ModerationStatus checking={sending} blockedReason={blockedReason} isHe={isHe} />
                {attachedFile && (
                  <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                    <span className="truncate">{attachedFile.name}</span>
                    <button type="button" onClick={() => setAttachedFile(null)} aria-label={isHe ? 'הסר קובץ' : 'Remove file'}>
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
                <input ref={mediaInputRef} type="file" accept="image/*,video/*" className="hidden" onChange={handleFileChange} />
                <div className="flex items-end gap-2">
                  {/* attach menu (kit 09) — paperclip opens Photo/video */}
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => { setAttachOpen((o) => !o); setEmojiOpen(false); }}
                      className="btn-ghost p-2"
                      aria-label={isHe ? 'צרף קובץ' : 'Attach'}
                    >
                      <Paperclip className="h-4 w-4" />
                    </button>
                    {attachOpen && (
                      <>
                        <div className="fixed inset-0 z-10" onClick={() => setAttachOpen(false)} />
                        <div className="absolute bottom-full z-20 mb-2 min-w-[190px] rounded-lg border border-slate-200 bg-white p-1.5 shadow-lg dark:border-slate-700 dark:bg-slate-900 ltr:start-0 rtl:end-0">
                          <button
                            type="button"
                            onClick={() => { setAttachOpen(false); mediaInputRef.current?.click(); }}
                            className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-start text-sm text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
                          >
                            <ImageIcon className="h-4 w-4 text-pride-purple" />
                            {isHe ? 'תמונה או וידאו' : 'Photo or video'}
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                  {/* emoji picker (kit 09) */}
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => { setEmojiOpen((o) => !o); setAttachOpen(false); }}
                      className="btn-ghost p-2"
                      aria-label={isHe ? 'אימוג׳י' : 'Emoji'}
                    >
                      <Smile className="h-4 w-4" />
                    </button>
                    {emojiOpen && (
                      <>
                        <div className="fixed inset-0 z-10" onClick={() => setEmojiOpen(false)} />
                        <div className="absolute bottom-full z-20 mb-2 grid w-[216px] grid-cols-6 gap-1 rounded-lg border border-slate-200 bg-white p-2 shadow-lg dark:border-slate-700 dark:bg-slate-900 ltr:start-0 rtl:end-0">
                          {EMOJI_SET.map((em) => (
                            <button
                              key={em}
                              type="button"
                              onClick={() => addEmoji(em)}
                              className="rounded-md p-1 text-xl leading-none hover:bg-slate-100 dark:hover:bg-slate-800"
                            >
                              {em}
                            </button>
                          ))}
                        </div>
                      </>
                    )}
                  </div>
                  <textarea
                    ref={draftInputRef}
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

      <DeleteConversationDialog
        open={deleteTarget !== null}
        counterpartName={deleteTarget?.counterpart_name ?? ''}
        canDeleteForEveryone={deleteTarget ? !deleteTarget.other_seen : false}
        busy={deletingId !== null}
        isHe={isHe}
        onDeleteForMe={() => performDelete('me')}
        onDeleteForEveryone={() => performDelete('both')}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

// Rich empty inbox matching the design reference: two greyed-out skeleton panes
// (contact list on the left, ghost chat bubbles on the right) with a centred
// walkthrough card overlaid on top.
function EmptyMessages({ isHe, onGoToForum }: { isHe: boolean; onGoToForum: () => void }) {
  const steps = isHe
    ? ['פתחו את הפורום ומצאו דיון מעניין', 'לחצו על שם של חוקר/ת כדי לראות את הכרטיס שלו', 'בחרו "שליחת הודעה" כדי להתחיל שיחה']
    : ['Open the Forum and find a discussion', "Click any researcher's name to see their card", 'Choose "Send message" to start a chat'];

  return (
    <div className="mx-auto flex h-[calc(100vh-5rem)] w-full max-w-7xl flex-col py-6" dir={isHe ? 'rtl' : 'ltr'}>
      <h1 className="mb-4 shrink-0 text-2xl font-bold text-slate-800 dark:text-slate-100">
        {isHe ? 'הודעות' : 'Messages'}
      </h1>

      {/* two-pane skeleton + overlay — mirrors the design reference */}
      <div className="relative min-h-0 flex-1 overflow-hidden rounded-xl">

        {/* skeleton background — greyed out, non-interactive */}
        <div className="pointer-events-none absolute inset-0 grid grid-cols-[280px_1fr] opacity-40 grayscale select-none sm:grid-cols-[280px_1fr]">
          {/* skeleton contact list */}
          <div className="glass flex flex-col gap-1 border-e border-slate-200 p-3 dark:border-slate-700">
            {[72, 90, 56].map((w, i) => (
              <div key={i} className="flex items-center gap-3 rounded-lg px-2 py-2.5">
                <span className="h-11 w-11 shrink-0 rounded-full bg-slate-200 dark:bg-slate-700" />
                <div className="flex flex-1 flex-col gap-1.5">
                  <span className="block h-2.5 w-24 rounded-full bg-slate-200 dark:bg-slate-700" />
                  <span className="block h-2 rounded-full bg-slate-200 dark:bg-slate-700" style={{ width: w }} />
                </div>
              </div>
            ))}
          </div>
          {/* skeleton chat thread */}
          <div className="glass flex flex-col">
            <div className="flex items-center gap-3 border-b border-slate-200 px-4 py-3 dark:border-slate-700">
              <span className="h-9 w-9 shrink-0 rounded-full bg-slate-200 dark:bg-slate-700" />
              <span className="h-2.5 w-28 rounded-full bg-slate-200 dark:bg-slate-700" />
            </div>
            <div className="flex flex-1 flex-col gap-3 p-4">
              <span className="h-8 w-44 self-start rounded-2xl bg-slate-200 dark:bg-slate-700" />
              <span className="h-8 w-36 self-end rounded-2xl bg-slate-200 dark:bg-slate-700" />
              <span className="h-8 w-52 self-start rounded-2xl bg-slate-200 dark:bg-slate-700" />
            </div>
          </div>
        </div>

        {/* centred overlay card */}
        <div className="absolute inset-0 flex items-center justify-center p-6">
          <div className="glass w-full max-w-sm rounded-2xl px-6 py-10 text-center shadow-lg">
            <span className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-pride-purple/10">
              <MessageCircle className="h-7 w-7 text-pride-purple" />
            </span>
            <h2 className="mb-1 text-lg font-bold text-slate-900 dark:text-slate-100">
              {isHe ? 'אין הודעות עדיין' : 'No messages yet'}
            </h2>
            <p className="mb-5 text-sm text-slate-500 dark:text-slate-400">
              {isHe ? 'כך מתחילים שיחה עם חוקר/ת אחר/ת:' : "Here's how to start chatting with another researcher:"}
            </p>
            <ol className="mb-6 space-y-2 text-start">
              {steps.map((step, i) => (
                <li key={i} className="flex items-start gap-2.5 text-sm text-slate-600 dark:text-slate-300">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-pride-purple text-[11px] font-bold text-white">
                    {i + 1}
                  </span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
            <button type="button" onClick={onGoToForum} className="btn-primary mx-auto inline-flex items-center gap-2">
              <MessageCircle className="h-4 w-4" />
              {isHe ? 'למעבר לפורום' : 'Go to Forum'}
            </button>
          </div>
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
