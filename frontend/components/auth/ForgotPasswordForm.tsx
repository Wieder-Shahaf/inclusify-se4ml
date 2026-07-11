'use client';

import { useState, type ReactNode } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslations } from 'next-intl';
import Link from 'next/link';
import { forgotPassword } from '@/lib/api/auth';
import { Button, Card } from '@/components/ids';
import { TextField } from './TextField';
import { authTitleStyle, authFooterStyle, authLinkStyle } from './authStyles';

const schema = z.object({
  email: z.string().min(1, 'emailRequired').email('emailInvalid'),
});

type FormData = z.infer<typeof schema>;

type State = 'idle' | 'sent' | 'not_found' | 'oauth_user';

function IconCircle({ children, bg, fg }: { children: ReactNode; bg: string; fg: string }) {
  return (
    <div
      style={{
        width: 48,
        height: 48,
        borderRadius: 999,
        background: bg,
        color: fg,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        margin: '0 auto 16px',
      }}
    >
      {children}
    </div>
  );
}

export function ForgotPasswordForm({ locale }: { locale: string }) {
  const t = useTranslations('auth');
  const tv = useTranslations('auth.validation');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [state, setState] = useState<State>('idle');

  const { register, handleSubmit, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async (data: FormData) => {
    setIsSubmitting(true);
    try {
      await forgotPassword(data.email);
      setState('sent');
    } catch (error) {
      const detail = error instanceof Error ? error.message : '';
      if (detail === 'EMAIL_NOT_FOUND') {
        setState('not_found');
      } else if (detail === 'OAUTH_USER') {
        setState('oauth_user');
      } else {
        setState('sent'); // fallback: don't expose unexpected errors
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  if (state === 'sent') {
    return (
      <div style={{ width: '100%', maxWidth: 420 }}>
        <Card variant="glass" padding="lg" style={{ textAlign: 'center' }}>
          <IconCircle bg="var(--status-success-bg)" fg="var(--status-success)">
            <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
            </svg>
          </IconCircle>
          <h2 style={{ ...authTitleStyle, fontSize: 'var(--text-xl)', margin: '0 0 8px' }}>{t('resetLinkSent')}</h2>
          <p style={{ color: 'var(--text-muted)', margin: '0 0 24px' }}>{t('resetLinkSentDescription')}</p>
          <Link href={`/${locale}/login`} style={{ ...authLinkStyle, fontSize: 'var(--text-base)' }}>
            {t('backToLogin')}
          </Link>
        </Card>
      </div>
    );
  }

  if (state === 'not_found') {
    return (
      <div style={{ width: '100%', maxWidth: 420 }}>
        <Card variant="glass" padding="lg" style={{ textAlign: 'center' }}>
          <IconCircle bg="var(--status-warning-bg)" fg="var(--status-warning)">
            <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
            </svg>
          </IconCircle>
          <h2 style={{ ...authTitleStyle, fontSize: 'var(--text-xl)', margin: '0 0 8px' }}>{t('emailNotFound')}</h2>
          <p style={{ color: 'var(--text-muted)', margin: '0 0 24px' }}>{t('emailNotFoundDescription')}</p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <Link href={`/${locale}/register`} className="ids-btn ids-btn--primary ids-btn--block">
              <span>{t('signUp')}</span>
            </Link>
            <button
              type="button"
              onClick={() => setState('idle')}
              style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}
            >
              {t('tryDifferentEmail')}
            </button>
          </div>
        </Card>
      </div>
    );
  }

  if (state === 'oauth_user') {
    return (
      <div style={{ width: '100%', maxWidth: 420 }}>
        <Card variant="glass" padding="lg" style={{ textAlign: 'center' }}>
          <IconCircle bg="var(--status-info-bg)" fg="var(--status-info)">
            <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
              <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
              <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
              <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" />
              <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
            </svg>
          </IconCircle>
          <h2 style={{ ...authTitleStyle, fontSize: 'var(--text-xl)', margin: '0 0 8px' }}>{t('oauthAccountTitle')}</h2>
          <p style={{ color: 'var(--text-muted)', margin: '0 0 24px' }}>{t('oauthAccountDescription')}</p>
          <Link href={`/${locale}/login`} className="ids-btn ids-btn--primary ids-btn--block">
            <span>{t('goToLogin')}</span>
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div style={{ width: '100%', maxWidth: 420 }}>
      <Card variant="glass" padding="lg">
        <h1 style={{ ...authTitleStyle, margin: '0 0 8px' }}>{t('forgotPasswordTitle')}</h1>
        <p style={{ textAlign: 'center', color: 'var(--text-muted)', margin: '0 0 24px' }}>{t('forgotPasswordDescription')}</p>

        <form onSubmit={handleSubmit(onSubmit)} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <TextField
            label={t('email')}
            id="email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            error={errors.email && tv(errors.email.message as string)}
            {...register('email')}
          />

          <Button type="submit" block disabled={isSubmitting}>
            {isSubmitting ? '...' : t('sendResetLink')}
          </Button>
        </form>

        <p style={authFooterStyle}>
          <Link href={`/${locale}/login`} style={authLinkStyle}>
            {t('backToLogin')}
          </Link>
        </p>
      </Card>
    </div>
  );
}
