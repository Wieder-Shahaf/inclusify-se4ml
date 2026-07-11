'use client';

import { motion } from 'framer-motion';
import React, { useState, useEffect, useMemo } from 'react';
import { ArrowRight, Check } from 'lucide-react';

interface DemoPreviewProps {
  isHebrew: boolean;
  translations: {
    title: string;
    subtitle: string;
    label: string;
    issuesDetected: string;
    demoText: string;
    term1: string;
    suggestion1: string;
    term2: string;
    suggestion2: string;
    outdated: string;
    biased: string;
  };
}

const SEV: Record<string, { bg: string; color: string }> = {
  outdated: { bg: 'var(--sev-outdated-bg)', color: 'var(--sev-outdated)' },
  biased: { bg: 'var(--sev-biased-bg)', color: 'var(--sev-biased)' },
};

function Dot({ c }: { c: string }) {
  return <span style={{ width: 12, height: 12, borderRadius: 999, background: c }} />;
}

const DemoPreview = React.memo(function DemoPreview({ isHebrew, translations }: DemoPreviewProps) {
  const [activeHighlight, setActiveHighlight] = useState<number | null>(null);

  // Build highlights based on translations (indexOf keeps both locales working)
  const highlights = useMemo(() => {
    const text = translations.demoText;
    const term1Start = text.indexOf(translations.term1);
    const term2Start = text.indexOf(translations.term2);

    return [
      {
        term: translations.term1,
        start: term1Start,
        end: term1Start + translations.term1.length,
        severity: 'outdated',
        suggestion: translations.suggestion1,
        severityLabel: translations.outdated,
      },
      {
        term: translations.term2,
        start: term2Start,
        end: term2Start + translations.term2.length,
        severity: 'biased',
        suggestion: translations.suggestion2,
        severityLabel: translations.biased,
      },
    ].filter((h) => h.start >= 0); // Only include highlights that are found in text
  }, [translations]);

  useEffect(() => {
    const interval = setInterval(() => {
      setActiveHighlight((prev) => (prev === null ? 0 : prev === highlights.length - 1 ? null : prev + 1));
    }, 2500);
    return () => clearInterval(interval);
  }, [highlights.length]);

  const renderHighlightedText = () => {
    const demoText = translations.demoText;
    const parts: React.ReactNode[] = [];
    let cursor = 0;

    const sortedHighlights = [...highlights].sort((a, b) => a.start - b.start);

    sortedHighlights.forEach((h, idx) => {
      if (h.start > cursor) {
        parts.push(<span key={`text-${idx}`}>{demoText.slice(cursor, h.start)}</span>);
      }

      const isActive = activeHighlight === idx;
      const sev = SEV[h.severity];
      parts.push(
        <motion.span
          key={`highlight-${idx}`}
          style={{
            position: 'relative',
            borderRadius: 4,
            padding: '0 3px',
            cursor: 'pointer',
            background: sev.bg,
            borderBottom: `2px solid ${sev.color}`,
            boxShadow: isActive ? '0 0 0 2px rgb(123 97 255 / 0.5)' : 'none',
            transition: 'box-shadow .3s',
          }}
          animate={isActive ? { scale: [1, 1.02, 1] } : {}}
          transition={{ duration: 0.5 }}
        >
          {h.term}
          {isActive && (
            <motion.span
              initial={{ opacity: 0, y: 5, scale: 0.95 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              style={{
                position: 'absolute',
                left: isHebrew ? undefined : 0,
                right: isHebrew ? 0 : undefined,
                top: 'calc(100% + 12px)',
                zIndex: 10,
                width: 280,
                padding: 16,
                borderRadius: 'var(--radius-xl)',
                background: 'var(--surface-card)',
                boxShadow: 'var(--shadow-2xl)',
                border: '1px solid var(--border-subtle)',
                textAlign: isHebrew ? 'right' : 'left',
              }}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
                <span style={{ width: 10, height: 10, borderRadius: 999, background: sev.color }} />
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-muted)' }}>
                  {h.severityLabel}
                </span>
              </span>
              <span style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                <ArrowRight size={18} style={{ color: 'var(--brand)', flex: 'none', marginTop: 2, transform: isHebrew ? 'rotate(180deg)' : undefined }} />
                <span style={{ fontSize: 'var(--text-base)', color: 'var(--brand)', fontWeight: 500 }}>{h.suggestion}</span>
              </span>
            </motion.span>
          )}
        </motion.span>,
      );
      cursor = h.end;
    });

    if (cursor < demoText.length) {
      parts.push(<span key="text-end">{demoText.slice(cursor)}</span>);
    }

    return parts;
  };

  return (
    <section style={{ maxWidth: 900, margin: '0 auto', padding: '48px 16px' }}>
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5 }}
        style={{ textAlign: 'center', marginBottom: 32 }}
      >
        <h2 style={{ fontFamily: 'var(--font-heading)', fontWeight: 700, fontSize: 'var(--text-3xl)', color: 'var(--text-heading)', margin: '0 0 8px' }}>
          {translations.title}
        </h2>
        <p style={{ color: 'var(--text-muted)', margin: 0 }}>{translations.subtitle}</p>
      </motion.div>

      <motion.div
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5, delay: 0.1 }}
        style={{ borderRadius: 'var(--radius-xl)', border: '1px solid var(--border-subtle)', boxShadow: 'var(--shadow-2xl)', background: 'var(--surface-card)' }}
      >
        {/* Browser chrome */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            padding: '12px 16px',
            background: 'var(--surface-sunken)',
            borderBottom: '1px solid var(--border-subtle)',
            borderTopLeftRadius: 'var(--radius-xl)',
            borderTopRightRadius: 'var(--radius-xl)',
          }}
        >
          <span style={{ display: 'flex', gap: 6 }}>
            <Dot c="#f87171" />
            <Dot c="#fbbf24" />
            <Dot c="#34d399" />
          </span>
          <span style={{ flex: 1, textAlign: 'center' }}>
            <span style={{ padding: '4px 14px', borderRadius: 'var(--radius-md)', background: 'var(--surface-card)', fontFamily: 'var(--font-mono)', fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
              inclusify.app/analyze
            </span>
          </span>
        </div>

        {/* Content */}
        <div style={{ padding: '36px 40px', borderBottomLeftRadius: 'var(--radius-xl)', borderBottomRightRadius: 'var(--radius-xl)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 24, flexDirection: isHebrew ? 'row-reverse' : 'row' }}>
            <span style={{ padding: '6px 16px', borderRadius: 999, background: 'var(--brand-soft)', color: 'var(--brand)', fontSize: 'var(--text-sm)', fontWeight: 600 }}>
              {translations.label}
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 'var(--text-sm)', color: 'var(--text-muted)', flexDirection: isHebrew ? 'row-reverse' : 'row' }}>
              <Check size={16} style={{ color: 'var(--pride-green)' }} /> 2 {translations.issuesDetected}
            </span>
          </div>
          <div
            dir={isHebrew ? 'rtl' : 'ltr'}
            style={{ fontSize: 'var(--text-xl)', lineHeight: 1.7, color: 'var(--text-body)', minHeight: 120, textAlign: isHebrew ? 'right' : 'left' }}
          >
            {renderHighlightedText()}
          </div>
        </div>
      </motion.div>
    </section>
  );
});

export default DemoPreview;
