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

type State = 'idle' | 'sent';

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
      // M1: backend always returns 200 (generic response — no user
      // enumeration), so any successful call means "sent".
      await forgotPassword(data.email);
      setState('sent');
    } catch {
      setState('sent'); // don't expose unexpected errors either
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
          <p style={{ color: 'var(--text-muted)', margin: '0 0 12px' }}>{t('resetLinkSentDescription')}</p>
          {/* Shown to everyone (not just OAuth users) so it never reveals whether
              an email is registered — completes M1's anti-enumeration design. */}
          <p style={{ color: 'var(--text-muted)', fontSize: 'var(--text-sm)', margin: '0 0 24px' }}>{t('resetLinkSentGoogleHint')}</p>
          <Link href={`/${locale}/login`} style={{ ...authLinkStyle, fontSize: 'var(--text-base)' }}>
            {t('backToLogin')}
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
