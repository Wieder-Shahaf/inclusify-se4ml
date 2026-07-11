'use client';

import type { CSSProperties, ReactNode } from 'react';

export const authTitleStyle: CSSProperties = {
  textAlign: 'center',
  margin: '0 0 24px',
  fontFamily: 'var(--font-heading)',
  fontWeight: 700,
  fontSize: 'var(--text-2xl)',
  color: 'var(--text-heading)',
};

export const authFooterStyle: CSSProperties = {
  marginTop: 24,
  textAlign: 'center',
  fontSize: 'var(--text-sm)',
  color: 'var(--text-muted)',
};

export const authLinkStyle: CSSProperties = {
  color: 'var(--brand)',
  fontWeight: 500,
  textDecoration: 'none',
  fontSize: 'var(--text-sm)',
};

/** "or continue with" divider matching the design kit. */
export function AuthDivider({ label }: { label: ReactNode }) {
  return (
    <div style={{ position: 'relative', margin: '24px 0' }}>
      <div style={{ borderTop: '1px solid var(--border-subtle)' }} />
      <span
        style={{
          position: 'absolute',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%,-50%)',
          padding: '0 16px',
          background: 'var(--surface-card)',
          color: 'var(--text-muted)',
          fontSize: 'var(--text-sm)',
        }}
      >
        {label}
      </span>
    </div>
  );
}
