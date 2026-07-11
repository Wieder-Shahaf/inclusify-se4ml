'use client';

import { useState, useEffect, useRef } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslations, useLocale } from 'next-intl';
import { toast } from 'sonner';
import { Camera } from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { updateProfile, uploadAvatar } from '@/lib/api/auth';
import { UserAvatar } from '@/components/auth/UserAvatar';
import { AuthGuard } from '@/components/auth/AuthGuard';
import { useConfig } from '@/hooks/useConfig';
import ForumStatsCard from '@/components/forum/ForumStatsCard';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// photo_url is a relative path (/api/v1/users/avatar/…); resolve against the API host.
function avatarSrc(photoUrl?: string | null): string | undefined {
  if (!photoUrl) return undefined;
  return photoUrl.startsWith('http') ? photoUrl : `${API_BASE_URL}${photoUrl}`;
}

const profileSchema = z.object({
  full_name: z.string().max(200).optional().or(z.literal('')),
  profession: z.string().max(200).optional().or(z.literal('')),
  institution: z.string().max(200).optional().or(z.literal('')),
});

type ProfileFormData = z.infer<typeof profileSchema>;

function ProfileForm() {
  const t = useTranslations('profile');
  const locale = useLocale();
  const { user, getToken, refreshProfile } = useAuth();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const config = useConfig();

  const onAvatarChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ''; // allow re-picking the same file
    if (!file) return;
    const token = getToken();
    if (!token) return;
    setUploadingAvatar(true);
    try {
      await uploadAvatar(token, file);
      await refreshProfile();
      toast.success(t('saveSuccess'));
    } catch {
      toast.error(t('saveError'));
    } finally {
      setUploadingAvatar(false);
    }
  };

  const { register, handleSubmit, reset, formState: { errors, isDirty } } = useForm<ProfileFormData>({
    resolver: zodResolver(profileSchema),
  });

  useEffect(() => {
    if (user) {
      reset({
        full_name: user.full_name ?? '',
        profession: user.profession ?? '',
        institution: user.institution ?? '',
      });
    }
  }, [user, reset]);

  const onSubmit = async (data: ProfileFormData) => {
    const token = getToken();
    if (!token) return;
    setIsSubmitting(true);
    try {
      await updateProfile(token, {
        full_name: data.full_name || null,
        profession: data.profession || null,
        institution: data.institution || null,
      });
      await refreshProfile();
      toast.success(t('saveSuccess'));
      reset(data);
    } catch {
      toast.error(t('saveError'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex-1 w-full mx-auto px-4 py-12" style={{ maxWidth: 1200 }}>
      {config.forum && <ForumStatsCard locale={locale} />}
      <div className="w-full max-w-md mx-auto mt-10">
        <div className="glass p-8 rounded-2xl">
          <div className="flex items-center gap-4 mb-8">
            <div className="relative shrink-0">
              <UserAvatar email={user?.email ?? ''} src={avatarSrc(user?.photo_url)} size="lg" className="!w-16 !h-16 !text-xl" />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={uploadingAvatar}
                aria-label={locale === 'he' ? 'שינוי תמונת פרופיל' : 'Change profile picture'}
                className="absolute -end-1 -bottom-1 grid h-7 w-7 place-items-center rounded-full border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-sm disabled:opacity-50"
              >
                <Camera className="w-3.5 h-3.5 text-slate-600 dark:text-slate-300" />
              </button>
              <input ref={fileInputRef} type="file" accept="image/*" className="hidden" onChange={onAvatarChange} />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">
                {t('title')}
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400">{user?.email}</p>
            </div>
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
            <div>
              <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">
                {t('fullName')}
              </label>
              <input
                {...register('full_name')}
                className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-pride-purple"
                placeholder={t('fullNamePlaceholder')}
              />
              {errors.full_name && (
                <p className="text-xs text-red-500 mt-1">{errors.full_name.message}</p>
              )}
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">
                {t('profession')}
              </label>
              <input
                {...register('profession')}
                className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-pride-purple"
                placeholder={t('professionPlaceholder')}
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">
                {t('institution')}
              </label>
              <input
                {...register('institution')}
                className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-pride-purple"
                placeholder={t('institutionPlaceholder')}
              />
            </div>

            <button
              type="submit"
              disabled={isSubmitting || !isDirty}
              className="btn-primary w-full disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isSubmitting ? t('saving') : t('save')}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

export default function ProfilePage() {
  return (
    <AuthGuard>
      <ProfileForm />
    </AuthGuard>
  );
}
