'use client';

import * as Dialog from '@radix-ui/react-dialog';
import { Loader2, Trash2 } from 'lucide-react';

interface DeleteConversationDialogProps {
  open: boolean;
  counterpartName: string;
  /** When false, only "delete for me" is offered — the other person has already
   *  read the caller's messages, so the thread can't be recalled for everyone. */
  canDeleteForEveryone: boolean;
  busy: boolean;
  isHe: boolean;
  onDeleteForMe: () => void;
  onDeleteForEveryone: () => void;
  onCancel: () => void;
}

// Two-way conversation delete (WhatsApp-style): "for everyone" hard-deletes the
// thread but is only shown while the counterpart hasn't seen it; "for me" hides
// it from the caller only. The server re-checks the seen-guard regardless.
export default function DeleteConversationDialog({
  open,
  counterpartName,
  canDeleteForEveryone,
  busy,
  isHe,
  onDeleteForMe,
  onDeleteForEveryone,
  onCancel,
}: DeleteConversationDialogProps) {
  return (
    <Dialog.Root open={open} onOpenChange={(v) => { if (!v && !busy) onCancel(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm" />
        <Dialog.Content
          dir={isHe ? 'rtl' : 'ltr'}
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-sm -translate-x-1/2 -translate-y-1/2"
        >
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-slate-700 dark:bg-slate-900">
            <div className="flex items-start gap-3">
              <div className="shrink-0 rounded-full bg-red-50 p-2 dark:bg-red-900/20">
                <Trash2 className="h-5 w-5 text-red-500" />
              </div>
              <div className="min-w-0">
                <Dialog.Title className="text-base font-bold text-slate-900 dark:text-slate-100">
                  {isHe ? `מחיקת השיחה עם ${counterpartName}` : `Delete chat with ${counterpartName}`}
                </Dialog.Title>
                <Dialog.Description className="mt-1.5 text-sm leading-relaxed text-slate-500 dark:text-slate-400">
                  {canDeleteForEveryone
                    ? (isHe
                        ? 'ניתן למחוק את השיחה עבור שני הצדדים כל עוד הצד השני עוד לא צפה בהודעות.'
                        : "You can delete this chat for both of you while the other person hasn't seen your messages yet.")
                    : (isHe
                        ? 'הצד השני כבר צפה בהודעות, לכן ניתן למחוק רק עבורך.'
                        : 'The other person has already seen the messages, so you can only delete it for yourself.')}
                </Dialog.Description>
              </div>
            </div>

            <div className="mt-6 flex flex-col gap-2">
              {canDeleteForEveryone && (
                <button
                  type="button"
                  onClick={onDeleteForEveryone}
                  disabled={busy}
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-red-500 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-red-600 disabled:opacity-60"
                >
                  {busy && <Loader2 className="h-4 w-4 animate-spin" />}
                  {isHe ? 'מחיקה עבור כולם' : 'Delete for everyone'}
                </button>
              )}
              <button
                type="button"
                onClick={onDeleteForMe}
                disabled={busy}
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-red-500 px-4 py-2 text-sm font-medium text-red-500 transition-colors hover:bg-red-50 disabled:opacity-60 dark:hover:bg-red-900/20"
              >
                {busy && !canDeleteForEveryone && <Loader2 className="h-4 w-4 animate-spin" />}
                {isHe ? 'מחיקה עבורי בלבד' : 'Delete for me'}
              </button>
              <button
                type="button"
                onClick={onCancel}
                disabled={busy}
                className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium transition-colors hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                {isHe ? 'ביטול' : 'Cancel'}
              </button>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
