'use client';

import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslations } from 'next-intl';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { toast } from 'sonner';
import { resetPassword } from '@/lib/api/auth';
import { Button, Card } from '@/components/ids';
import { TextField } from './TextField';
import { authTitleStyle, authFooterStyle, authLinkStyle } from './authStyles';

const resetPasswordSchema = z.object({
  password: z.string().min(8, 'passwordMin'),
  confirmPassword: z.string().min(1, 'passwordRequired'),
}).refine((data) => data.password === data.confirmPassword, {
  message: 'passwordMatch',
  path: ['confirmPassword'],
});

type ResetPasswordFormData = z.infer<typeof resetPasswordSchema>;

export function ResetPasswordForm({ locale }: { locale: string }) {
  const t = useTranslations('auth');
  const tv = useTranslations('auth.validation');
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get('token');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const { register, handleSubmit, formState: { errors } } = useForm<ResetPasswordFormData>({
    resolver: zodResolver(resetPasswordSchema),
  });

  if (!token) {
    return (
      <div style={{ width: '100%', maxWidth: 420 }}>
        <Card variant="glass" padding="lg" style={{ textAlign: 'center' }}>
          <div
            style={{
              width: 48,
              height: 48,
              borderRadius: 999,
              background: 'var(--status-danger-bg)',
              color: 'var(--status-danger)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              margin: '0 auto 16px',
            }}
          >
            <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4.5c-.77-.833-2.694-.833-3.464 0L3.34 16.5c-.77.833.192 2.5 1.732 2.5z" />
            </svg>
          </div>
          <h2 style={{ ...authTitleStyle, fontSize: 'var(--text-xl)', margin: '0 0 16px' }}>{t('invalidResetToken')}</h2>
          <Link href={`/${locale}/forgot-password`} style={{ ...authLinkStyle, fontSize: 'var(--text-base)' }}>
            {t('sendResetLink')}
          </Link>
        </Card>
      </div>
    );
  }

  const onSubmit = async (data: ResetPasswordFormData) => {
    setIsSubmitting(true);
    try {
      await resetPassword(token, data.password);
      toast.success(t('resetPasswordSuccess'));
      router.push(`/${locale}/login`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t('errors.generic'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div style={{ width: '100%', maxWidth: 420 }}>
      <Card variant="glass" padding="lg">
        <h1 style={authTitleStyle}>{t('resetPasswordTitle')}</h1>

        <form onSubmit={handleSubmit(onSubmit)} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <TextField
            label={t('newPassword')}
            id="password"
            type="password"
            autoComplete="new-password"
            error={errors.password && tv(errors.password.message as string)}
            {...register('password')}
          />

          <TextField
            label={t('confirmNewPassword')}
            id="confirmPassword"
            type="password"
            autoComplete="new-password"
            error={errors.confirmPassword && tv(errors.confirmPassword.message as string)}
            {...register('confirmPassword')}
          />

          <Button type="submit" block disabled={isSubmitting}>
            {isSubmitting ? '...' : t('resetPassword')}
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
