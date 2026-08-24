'use client';

import { useEffect, useRef } from 'react';
import { useLocale } from 'next-intl';
import { fetchWsTicket } from '@/lib/api/client';

const WS_BASE_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/^http/, 'ws');
const RECONNECT_DELAY_MS = 3000;

/**
 * Per-user real-time channel (CONTRACT-WS): connects to
 * /api/v1/admin/ws/user and dispatches each `{event, ...}` envelope to the
 * matching handler. Generic over `event` so any feature (DMs today,
 * notifications later) can subscribe without owning the connection.
 * Reconnects after a short delay on drop; a 4001 close (bad/expired token)
 * redirects to login instead of retrying.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- envelope shape varies per event
export function useUserChannel(handlers: Record<string, (msg: any) => void>) {
  const locale = useLocale();
  const handlersRef = useRef(handlers);
  useEffect(() => {
    handlersRef.current = handlers;
  });

  useEffect(() => {
    if (typeof window === 'undefined') return;
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const connect = async () => {
      const token = localStorage.getItem('auth_token');
      if (!token) return;

      let ticket: string | null;
      try {
        ticket = await fetchWsTicket();
      } catch {
        // fetchWithAuth already redirected to login on 401; anything else
        // (e.g. a transient 502 during a backend restart) should retry like
        // a dropped socket would, not kill the channel for the page's life.
        if (!cancelled) reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
        return;
      }
      if (!ticket) {
        if (!cancelled) reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
        return;
      }
      if (cancelled) return;

      ws = new WebSocket(`${WS_BASE_URL}/api/v1/admin/ws/user?ticket=${encodeURIComponent(ticket)}`);
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          handlersRef.current[msg.event]?.(msg);
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onclose = (ev) => {
        if (cancelled) return;
        if (ev.code === 4001) {
          window.location.href = `/${locale}/login`;
          return;
        }
        reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
      };
    };

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [locale]);
}
