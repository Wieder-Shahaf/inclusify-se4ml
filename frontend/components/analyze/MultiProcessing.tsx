'use client';

import Link from 'next/link';
import { Sparkles, FolderOpen } from 'lucide-react';
import { Button } from '@/components/ids';

interface MultiProcessingProps {
  count: number;
  historyHref: string;
  onUploadMore: () => void;
}

// Multi-document intake confirmation (Epic B queue). The batch upload has
// already enqueued the jobs; analysis runs in the background and each report
// opens from My Analyses. Copy is inline English — no existing i18n keys.
export default function MultiProcessing({ count, historyHref, onUploadMore }: MultiProcessingProps) {
  return (
    <div style={{ minHeight: 460, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
      <div style={{ width: '100%', maxWidth: 460, borderRadius: 'var(--radius-2xl)', background: 'var(--surface-glass)', backdropFilter: 'blur(var(--glass-blur))', border: '1px solid var(--border-glass)', boxShadow: 'var(--shadow-soft-xl)', padding: 36, textAlign: 'center' }}>
        <div style={{ position: 'relative', width: 96, height: 96, margin: '0 auto 20px' }}>
          <div style={{ position: 'absolute', inset: -18, background: 'linear-gradient(to bottom right, rgb(123 97 255 / 0.45), rgb(255 83 161 / 0.45))', filter: 'blur(30px)', borderRadius: 999 }} />
          <div style={{ position: 'relative', width: '100%', height: '100%', borderRadius: 'var(--radius-2xl)', background: 'var(--gradient-brand)', boxShadow: 'var(--shadow-brand)', display: 'grid', placeItems: 'center' }}>
            <Sparkles width={40} height={40} style={{ color: '#fff' }} />
          </div>
        </div>

        <h2 style={{ margin: '0 0 8px', fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: 'var(--text-xl)', color: 'var(--text-heading)' }}>On it!</h2>
        <p style={{ margin: '0 0 22px', fontSize: 'var(--text-sm)', color: 'var(--text-muted)', lineHeight: 1.6 }}>
          Analyzing your {count} document{count === 1 ? '' : 's'} now. This runs in the background — track progress and open each report from <strong style={{ color: 'var(--text-body)' }}>My Analyses</strong>.
        </p>

        <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
          <Link href={historyHref}>
            <Button variant="primary" leadingIcon={<FolderOpen width={16} height={16} />}>Go to My Analyses</Button>
          </Link>
          <Button variant="ghost" onClick={onUploadMore}>Upload more</Button>
        </div>
      </div>
    </div>
  );
}
