'use client';

import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslations } from 'next-intl';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { toast } from 'sonner';
import { useAuth } from '@/contexts/AuthContext';
import { Button, Card } from '@/components/ids';
import { GoogleSignInButton } from './GoogleSignInButton';
import { TextField } from './TextField';
import { AuthDivider, authTitleStyle, authFooterStyle, authLinkStyle } from './authStyles';

const loginSchema = z.object({
  email: z.string().min(1, 'emailRequired').email('emailInvalid'),
  password: z.string().min(1, 'passwordRequired'),
});

type LoginFormData = z.infer<typeof loginSchema>;

export function LoginForm({ locale }: { locale: string }) {
  const t = useTranslations('auth');
  const tv = useTranslations('auth.validation');
  const { login } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const { register, handleSubmit, formState: { errors } } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (data: LoginFormData) => {
    setIsSubmitting(true);
    try {
      await login(data.email, data.password);
      toast.success(t('loginSuccess'));

      // M5: only follow same-origin relative paths — an absolute/protocol-
      // relative returnUrl would redirect the freshly-authenticated user off-site.
      const returnUrl = searchParams.get('returnUrl') || `/${locale}`;
      const safeReturnUrl = returnUrl.startsWith('/') && !returnUrl.startsWith('//') && !returnUrl.startsWith('/\\')
        ? returnUrl
        : `/${locale}`;
      router.push(safeReturnUrl);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t('errors.generic'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div style={{ width: '100%', maxWidth: 420 }}>
      <Card variant="glass" padding="lg">
        <h1 style={authTitleStyle}>{t('login')}</h1>

        <GoogleSignInButton />

        <AuthDivider label={t('orContinueWith')} />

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

          <TextField
            label={t('password')}
            id="password"
            type="password"
            autoComplete="current-password"
            error={errors.password && tv(errors.password.message as string)}
            labelAccessory={
              <Link href={`/${locale}/forgot-password`} style={authLinkStyle}>
                {t('forgotPassword')}
              </Link>
            }
            {...register('password')}
          />

          <Button type="submit" block disabled={isSubmitting}>
            {isSubmitting ? t('loggingIn') : t('signIn')}
          </Button>
        </form>

        <p style={authFooterStyle}>
          {t('noAccount')}{' '}
          <Link href={`/${locale}/register`} style={authLinkStyle}>
            {t('signUp')}
          </Link>
        </p>
      </Card>
    </div>
  );
}
