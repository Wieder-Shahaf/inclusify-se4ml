'use client';

import { useState } from 'react';

// Hash function for consistent color per email
function hashCode(str: string): number {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = str.charCodeAt(i) + ((hash << 5) - hash);
  }
  return hash;
}

const AVATAR_COLORS = [
  'bg-red-500', 'bg-orange-500', 'bg-amber-500', 'bg-yellow-500',
  'bg-lime-500', 'bg-green-500', 'bg-emerald-500', 'bg-teal-500',
  'bg-cyan-500', 'bg-sky-500', 'bg-blue-500', 'bg-indigo-500',
  'bg-violet-500', 'bg-purple-500', 'bg-fuchsia-500', 'bg-pink-500',
];

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// photo_url is a relative serve path (/api/v1/users/avatar/…); resolve against
// the API host. Callers can pass the raw user.photo_url via `photoUrl`.
function resolvePhoto(src?: string, photoUrl?: string | null): string | undefined {
  if (src) return src;
  if (!photoUrl) return undefined;
  return photoUrl.startsWith('http') ? photoUrl : `${API_BASE_URL}${photoUrl}`;
}

interface UserAvatarProps {
  email: string;
  /** Already-resolved absolute photo URL. */
  src?: string;
  /** Raw users.photo_url (relative or absolute); resolved against the API host. */
  photoUrl?: string | null;
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}

const SIZE_CLASSES = {
  sm: 'w-6 h-6 text-xs',
  md: 'w-8 h-8 text-sm',
  lg: 'w-10 h-10 text-base',
};

export function UserAvatar({ email, src, photoUrl, size = 'md', className = '' }: UserAvatarProps) {
  const resolved = resolvePhoto(src, photoUrl);
  // A stored photo_url can point at a blob that no longer exists (404) — a
  // CSS background-image fails silently into an invisible empty circle, so
  // render an <img> and fall back to the initials avatar on error.
  const [broken, setBroken] = useState(false);
  if (resolved && !broken) {
    return (
      <img
        src={resolved}
        onError={() => setBroken(true)}
        className={`${SIZE_CLASSES[size]} rounded-full object-cover flex-none ${className}`}
        alt={`Avatar for ${email}`}
      />
    );
  }

  // Get first two characters (handles single-char emails)
  const initials = email.slice(0, 2).toUpperCase();

  // Consistent color based on email hash
  const colorIndex = Math.abs(hashCode(email)) % AVATAR_COLORS.length;
  const bgColor = AVATAR_COLORS[colorIndex];

  return (
    <div
      className={`${SIZE_CLASSES[size]} ${bgColor} rounded-full flex items-center justify-center text-white font-medium ${className}`}
      aria-label={`Avatar for ${email}`}
    >
      {initials}
    </div>
  );
}
