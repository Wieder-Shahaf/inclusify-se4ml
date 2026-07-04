'use client';

import useSWR from 'swr';
import { AppConfig, getConfig } from '@/lib/api/client';

const OFF: AppConfig = { queue: false, forum: false };

/** NFR-X9 capability check — gates P2-only UI (queue, forum) on the backend
 *  config. Flags read as off until loaded, so gated UI never flashes in. */
export function useConfig(): AppConfig {
  const { data } = useSWR<AppConfig>('app-config', getConfig, {
    revalidateOnFocus: false,
    dedupingInterval: 60000,
  });
  return data ?? OFF;
}
