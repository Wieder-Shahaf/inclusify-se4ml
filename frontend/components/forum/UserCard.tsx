'use client';

import { createContext, useContext, useState, type ReactNode } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { useParams, useRouter } from 'next/navigation';
import { MessageCircle, X } from 'lucide-react';
import { UserAvatar } from '@/components/auth/UserAvatar';

interface UserCardTarget {
  userId: string;
  name: string;
}

const UserCardContext = createContext<((target: UserCardTarget) => void) | null>(null);

export function useOpenUserCard() {
  const open = useContext(UserCardContext);
  if (!open) throw new Error('useOpenUserCard must be used within UserCardProvider');
  return open;
}

export function UserCardProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<UserCardTarget | null>(null);
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const router = useRouter();

  return (
    <UserCardContext.Provider value={setTarget}>
      {children}
      <Dialog.Root open={!!target} onOpenChange={(open) => !open && setTarget(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/50 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
          <Dialog.Content
            className="fixed left-1/2 top-1/2 z-50 w-full max-w-xs -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-slate-200 bg-white p-6 text-center shadow-2xl dark:border-slate-700 dark:bg-slate-900 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95"
            dir={isHe ? 'rtl' : 'ltr'}
          >
            <Dialog.Close className="absolute end-3 top-3 rounded-full p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800">
              <X className="h-4 w-4" />
              <span className="sr-only">{isHe ? 'סגור' : 'Close'}</span>
            </Dialog.Close>
            {target && (
              <>
                <div className="mx-auto mb-3 flex justify-center">
                  <UserAvatar email={target.name} size="lg" />
                </div>
                <Dialog.Title className="text-base font-bold text-slate-900 dark:text-slate-100">
                  {target.name}
                </Dialog.Title>
                <Dialog.Description className="sr-only">
                  {isHe ? 'פרטי משתמש ואפשרות לשלוח הודעה' : 'User details and an option to send a message'}
                </Dialog.Description>
                <button
                  type="button"
                  onClick={() => {
                    const to = target.userId;
                    const name = target.name;
                    setTarget(null);
                    router.push(`/${locale}/forum/messages?to=${encodeURIComponent(to)}&name=${encodeURIComponent(name)}`);
                  }}
                  className="btn-primary mt-5 inline-flex w-full items-center justify-center gap-2"
                >
                  <MessageCircle className="h-4 w-4" />
                  {isHe ? 'שליחת הודעה' : 'Send message'}
                </button>
              </>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </UserCardContext.Provider>
  );
}
