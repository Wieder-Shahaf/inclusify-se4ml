'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useTranslations, useLocale } from 'next-intl';
import { usePathname, useRouter } from 'next/navigation';
import Image from 'next/image';
import {
  Menu,
  Home,
  BookOpen,
  Users,
  MessageCircle,
  LayoutDashboard,
  User,
  History,
  LogIn,
  LogOut,
} from 'lucide-react';
import LanguageSwitcher from './LanguageSwitcher';
import ThemeToggle from './ThemeToggle';
import { useAuth } from '@/contexts/AuthContext';
import { UserDropdown } from '@/components/auth/UserDropdown';
import { cn } from '@/lib/utils';
import ContactModal from '@/components/ContactModal';
import { useConfig } from '@/hooks/useConfig';
import { NotificationBell } from '@/components/forum/NotificationBell';
import { UserChannelListener } from '@/components/UserChannelListener';
import { Button } from '@/components/ids';
import {
  Sheet,
  SheetContent,
  SheetTrigger,
  SheetClose,
  SheetTitle,
} from '@/components/ui/sheet';

export default function Navbar() {
  const t = useTranslations('app');
  const tc = useTranslations('contact');
  const ta = useTranslations('auth');
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const { user, isLoading, logout } = useAuth();
  const [contactOpen, setContactOpen] = useState(false);
  const config = useConfig();

  const home = `/${locale}`;
  const isLanding = pathname === home;
  const showCta = !pathname.includes('/analyze');

  // Left-side nav links. The analyze entry point lives only in the top-right
  // CTA — no duplicate "Analyze" link on the left.
  const navLinks = [
    { href: `/${locale}/glossary`, label: t('glossary') },
    // Forum is capability-gated (NFR-X9): absent unless the backend enables it
    ...(config.forum ? [{ href: `/${locale}/forum`, label: t('forum') }] : []),
    // Messages link — only for logged-in users when forum is enabled
    ...(config.forum && user
      ? [{ href: `/${locale}/forum/messages`, label: locale === 'he' ? 'הודעות' : 'Messages' }]
      : []),
    // Dashboard link only for site_admin
    ...(user?.role === 'site_admin'
      ? [{ href: `/${locale}/admin`, label: t('admin') }]
      : []),
  ];

  const handleLogout = () => {
    logout();
    router.push(home);
  };

  // Shared drawer-item styling (mobile menu)
  const drawerItem = (active: boolean, danger = false) =>
    cn(
      'flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm text-start w-full transition-colors',
      danger
        ? 'text-red-600 dark:text-red-400 hover:bg-red-500/10'
        : active
          ? 'bg-pride-purple/10 text-pride-purple font-bold'
          : 'text-slate-700 dark:text-slate-300 font-medium hover:bg-slate-100 dark:hover:bg-slate-800',
    );

  return (
    <header className="container-px sticky top-0 z-40 backdrop-blur supports-[backdrop-filter]:bg-white/60 supports-[backdrop-filter]:dark:bg-slate-950/60">
      <div className="mx-auto max-w-7xl">
        <nav className="flex items-center justify-between gap-2 py-3">
          {/* Left: logo + wordmark + desktop links */}
          <div className="flex min-w-0 items-center gap-6">
            <Link href={home} className="flex flex-none items-center gap-2.5">
              <Image
                src="/only_flag.png"
                alt="Inclusify"
                width={48}
                height={48}
                className="h-9 w-auto"
              />
              <span className="brand-raleway hidden text-2xl font-extrabold tracking-tight text-slate-800 dark:text-slate-100 sm:inline">
                {t('title')}
              </span>
            </Link>
            <div className="hidden items-center gap-5 md:flex">
              {navLinks.map((link) => {
                const isActive = pathname === link.href;
                return (
                  <Link
                    key={link.href}
                    href={link.href}
                    className={cn(
                      'text-sm transition-colors',
                      isActive
                        ? 'font-bold text-pride-purple'
                        : 'font-medium text-slate-700 hover:text-pride-purple dark:text-slate-300',
                    )}
                  >
                    {link.label}
                  </Link>
                );
              })}
            </div>
          </div>

          {/* Right: controls */}
          <div className="flex items-center gap-2 sm:gap-3">
            {/* Desktop-only cluster */}
            <div className="hidden items-center gap-3 md:flex">
              <LanguageSwitcher />
              <ThemeToggle />
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setContactOpen(true)}
                aria-haspopup="dialog"
              >
                {tc('button')}
              </Button>
              {!isLoading &&
                (user ? (
                  <>
                    {config.forum && <NotificationBell />}
                    <UserDropdown />
                  </>
                ) : (
                  <Link
                    href={`/${locale}/login`}
                    className="text-sm font-medium text-slate-700 transition-colors hover:text-pride-purple dark:text-slate-300"
                  >
                    {t('login')}
                  </Link>
                ))}
            </div>

            {/* CTA — hidden on /analyze; visible on all breakpoints */}
            {showCta && (
              <Link
                href={`/${locale}/analyze`}
                className="ids-btn ids-btn--primary ids-btn--sm"
              >
                <span>{t('cta')}</span>
              </Link>
            )}

            {/* The single per-user WS listener (sound + one toast), mounted once
                so the two responsive bells don't double-fire. It carries forum
                notifications AND queue report_ready, so it is gated on either
                feature -- gating it on config.forum alone killed the queue's
                "your report is ready" notification whenever the forum was off. */}
            {!isLoading && user && (config.forum || config.queue) && (
              <UserChannelListener forum={config.forum} queue={config.queue} />
            )}

            {/* Mobile-only: bell (logged in) + hamburger drawer */}
            {!isLoading && user && config.forum && (
              <span className="md:hidden">
                <NotificationBell />
              </span>
            )}
            <Sheet>
              <SheetTrigger asChild>
                <button
                  type="button"
                  className="inline-flex h-9 w-9 items-center justify-center rounded-full text-slate-700 transition-colors hover:bg-slate-900/5 md:hidden dark:text-slate-300 dark:hover:bg-white/5"
                  aria-label="Menu"
                >
                  <Menu className="h-5 w-5" />
                </button>
              </SheetTrigger>
              <SheetContent side="right" className="w-72 p-4">
                <SheetTitle className="sr-only">{t('title')}</SheetTitle>
                <nav className="mt-6 flex flex-col gap-1">
                  <SheetClose asChild>
                    <Link href={home} className={drawerItem(isLanding)}>
                      <Home className="h-[17px] w-[17px]" />
                      {locale === 'he' ? 'בית' : 'Home'}
                    </Link>
                  </SheetClose>
                  <SheetClose asChild>
                    <Link
                      href={`/${locale}/glossary`}
                      className={drawerItem(pathname === `/${locale}/glossary`)}
                    >
                      <BookOpen className="h-[17px] w-[17px]" />
                      {t('glossary')}
                    </Link>
                  </SheetClose>
                  {config.forum && (
                    <SheetClose asChild>
                      <Link
                        href={`/${locale}/forum`}
                        className={drawerItem(pathname === `/${locale}/forum`)}
                      >
                        <Users className="h-[17px] w-[17px]" />
                        {t('forum')}
                      </Link>
                    </SheetClose>
                  )}
                  {config.forum && user && (
                    <SheetClose asChild>
                      <Link
                        href={`/${locale}/forum/messages`}
                        className={drawerItem(
                          pathname === `/${locale}/forum/messages`,
                        )}
                      >
                        <MessageCircle className="h-[17px] w-[17px]" />
                        {locale === 'he' ? 'הודעות' : 'Messages'}
                      </Link>
                    </SheetClose>
                  )}
                  {user?.role === 'site_admin' && (
                    <SheetClose asChild>
                      <Link
                        href={`/${locale}/admin`}
                        className={drawerItem(pathname === `/${locale}/admin`)}
                      >
                        <LayoutDashboard className="h-[17px] w-[17px]" />
                        {t('admin')}
                      </Link>
                    </SheetClose>
                  )}

                  <div className="my-1 border-t border-slate-200/70 dark:border-slate-800/70" />

                  {user ? (
                    <>
                      <SheetClose asChild>
                        <Link
                          href={`/${locale}/profile`}
                          className={drawerItem(pathname === `/${locale}/profile`)}
                        >
                          <User className="h-[17px] w-[17px]" />
                          {t('profile')}
                        </Link>
                      </SheetClose>
                      <SheetClose asChild>
                        <Link
                          href={`/${locale}/history`}
                          className={drawerItem(pathname === `/${locale}/history`)}
                        >
                          <History className="h-[17px] w-[17px]" />
                          {t('myAnalyses')}
                        </Link>
                      </SheetClose>
                      <SheetClose asChild>
                        <button
                          type="button"
                          onClick={handleLogout}
                          className={drawerItem(false, true)}
                        >
                          <LogOut className="h-[17px] w-[17px]" />
                          {ta('logout')}
                        </button>
                      </SheetClose>
                    </>
                  ) : (
                    <SheetClose asChild>
                      <Link
                        href={`/${locale}/login`}
                        className={drawerItem(pathname === `/${locale}/login`)}
                      >
                        <LogIn className="h-[17px] w-[17px]" />
                        {t('login')}
                      </Link>
                    </SheetClose>
                  )}

                  <div className="my-1 border-t border-slate-200/70 dark:border-slate-800/70" />

                  <div className="flex items-center gap-2 px-3 py-2">
                    <LanguageSwitcher />
                    <ThemeToggle />
                  </div>
                </nav>
              </SheetContent>
            </Sheet>
          </div>
        </nav>

        {/* Bottom hairline — not on landing, not on mobile */}
        {!isLanding && (
          <div className="hidden h-px bg-gradient-to-r from-transparent via-slate-200/60 to-transparent md:block dark:via-slate-800/60" />
        )}
      </div>
      <ContactModal open={contactOpen} onClose={() => setContactOpen(false)} />
    </header>
  );
}
