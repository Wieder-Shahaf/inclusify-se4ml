'use client';

import { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useLocale } from 'next-intl';
import { toast } from 'sonner';

// CONTRACT-OAUTH-FRAGMENT (H2): the backend puts the access token in the URL
// fragment (never sent to servers/proxies/logs), not the query string.
// auth_return_url (M5) holds a full href captured before leaving for Google;
// only follow it if it still points at this origin, else fall back to
// /{locale} — otherwise a tampered/stale value could send the freshly
// authenticated user off-site.
function getSafeReturnUrl(locale: string): string {
  const raw = localStorage.getItem('auth_return_url');
  localStorage.removeItem('auth_return_url');
  if (!raw) return `/${locale}`;
  const sameOrigin = raw.startsWith(`${window.location.origin}/`);
  const relative = raw.startsWith('/') && !raw.startsWith('//') && !raw.startsWith('/\\');
  return sameOrigin || relative ? raw : `/${locale}`;
}

function OAuthCallbackContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const locale = useLocale();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const handleCallback = async () => {
      const errorParam = searchParams.get('error');
      if (errorParam) {
        setError('OAuth authentication failed. Please try again.');
        toast.error('OAuth authentication failed');
        setTimeout(() => router.push(`/${locale}/login`), 2000);
        return;
      }

      const hashParams = new URLSearchParams(window.location.hash.slice(1));
      const token = hashParams.get('access_token');
      // Clear the fragment immediately so it never lingers in history/back-nav.
      history.replaceState(null, '', window.location.pathname + window.location.search);

      const returnUrl = getSafeReturnUrl(locale);

      if (token) {
        localStorage.setItem('auth_token', token);

        const expiry = new Date();
        expiry.setDate(expiry.getDate() + 30);
        localStorage.setItem('auth_token_expiry', expiry.toISOString());

        toast.success('Successfully signed in with Google!');

        window.location.href = returnUrl;
      } else {
        window.location.href = returnUrl;
      }
    };

    handleCallback();
  }, [searchParams, router, locale]);

  if (error) {
    return (
      <div className="flex-1 flex items-center justify-center py-12">
        <div className="text-center">
          <p className="text-red-500 mb-4">{error}</p>
          <p className="text-slate-600 dark:text-slate-400">Redirecting to login...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex items-center justify-center py-12">
      <div className="text-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-pride-purple mx-auto mb-4" />
        <p className="text-slate-600 dark:text-slate-400">Completing sign in...</p>
      </div>
    </div>
  );
}

function LoadingSpinner() {
  return (
    <div className="flex-1 flex items-center justify-center py-12">
      <div className="text-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-pride-purple mx-auto mb-4" />
        <p className="text-slate-600 dark:text-slate-400">Loading...</p>
      </div>
    </div>
  );
}

export default function OAuthCallbackClient() {
  return (
    <Suspense fallback={<LoadingSpinner />}>
      <OAuthCallbackContent />
    </Suspense>
  );
}
