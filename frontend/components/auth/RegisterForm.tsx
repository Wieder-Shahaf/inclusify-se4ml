'use client';

import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslations } from 'next-intl';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { toast } from 'sonner';
import { useAuth } from '@/contexts/AuthContext';
import { Button, Card } from '@/components/ids';
import { GoogleSignInButton } from './GoogleSignInButton';
import { TextField } from './TextField';
import { AuthDivider, authTitleStyle, authFooterStyle, authLinkStyle } from './authStyles';

const registerSchema = z.object({
  email: z.string().min(1, 'emailRequired').email('emailInvalid'),
  password: z.string().min(8, 'passwordMin'),
  confirmPassword: z.string().min(1, 'passwordRequired'),
}).refine((data) => data.password === data.confirmPassword, {
  message: 'passwordMatch',
  path: ['confirmPassword'],
});

type RegisterFormData = z.infer<typeof registerSchema>;

export function RegisterForm({ locale }: { locale: string }) {
  const t = useTranslations('auth');
  const tv = useTranslations('auth.validation');
  const { register: registerUser } = useAuth();
  const router = useRouter();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const { register, handleSubmit, formState: { errors } } = useForm<RegisterFormData>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (data: RegisterFormData) => {
    setIsSubmitting(true);
    try {
      await registerUser(data.email, data.password);
      toast.success(t('registerSuccess'));
      router.push(`/${locale}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t('errors.generic'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div style={{ width: '100%', maxWidth: 420 }}>
      <Card variant="glass" padding="lg">
        <h1 style={authTitleStyle}>{t('register')}</h1>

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
            autoComplete="new-password"
            error={errors.password && tv(errors.password.message as string)}
            {...register('password')}
          />

          <TextField
            label={t('confirmPassword')}
            id="confirmPassword"
            type="password"
            autoComplete="new-password"
            error={errors.confirmPassword && tv(errors.confirmPassword.message as string)}
            {...register('confirmPassword')}
          />

          <Button type="submit" block disabled={isSubmitting}>
            {isSubmitting ? t('registering') : t('signUp')}
          </Button>
        </form>

        <p style={authFooterStyle}>
          {t('hasAccount')}{' '}
          <Link href={`/${locale}/login`} style={authLinkStyle}>
            {t('signIn')}
          </Link>
        </p>
      </Card>
    </div>
  );
}
