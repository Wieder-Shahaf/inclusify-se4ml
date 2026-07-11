'use client';

import { motion } from 'framer-motion';
import Link from 'next/link';
import { ArrowRight, Sparkles } from 'lucide-react';
import { Badge } from '@/components/ids';

interface HeroSectionProps {
  locale: string;
  isHebrew: boolean;
  translations: {
    headline: string;
    headlineTop: string;
    headlineBottom: string;
    subheadline: string;
    cta: string;
    secondaryCta: string;
    badge: string;
    trustFree: string;
    trustNoSignup: string;
    trustPrivacy: string;
  };
}

function TrustDot({ color, label }: { color: string; label: string }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
      <span style={{ width: 8, height: 8, borderRadius: 999, background: color }} />
      {label}
    </span>
  );
}

export default function HeroSection({ locale, isHebrew, translations }: HeroSectionProps) {
  return (
    <section style={{ maxWidth: 900, margin: '0 auto', textAlign: 'center', padding: '36px 16px 8px' }}>
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }} style={{ marginBottom: 22 }}>
        <Badge tone="brand" icon={<Sparkles size={14} />}>{translations.badge}</Badge>
      </motion.div>

      <motion.h1
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, delay: 0.1 }}
        className={isHebrew ? 'hebrew-hero' : undefined}
        style={{
          fontFamily: 'var(--font-heading)',
          fontWeight: isHebrew ? 300 : 900,
          fontSize: 'clamp(40px, 6vw, 68px)',
          lineHeight: 1.08,
          letterSpacing: 'var(--tracking-tighter)',
          margin: '0 0 22px',
          color: 'var(--text-heading)',
        }}
      >
        <span style={{ display: 'block' }}>{translations.headlineTop}</span>
        <span
          className="animate-gradient"
          style={{
            display: 'block',
            background: 'var(--gradient-brand-text)',
            backgroundSize: '200% auto',
            WebkitBackgroundClip: 'text',
            backgroundClip: 'text',
            color: 'transparent',
          }}
        >
          {translations.headlineBottom}
        </span>
      </motion.h1>

      <motion.p
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, delay: 0.2 }}
        style={{ fontSize: 'var(--text-xl)', color: 'var(--text-body)', maxWidth: 640, margin: '0 auto 32px', lineHeight: 'var(--leading-relaxed)' }}
      >
        {translations.subheadline}
      </motion.p>

      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, delay: 0.3 }}
        style={{ display: 'flex', gap: 16, justifyContent: 'center', flexWrap: 'wrap' }}
      >
        <Link href={`/${locale}/analyze`} className="ids-btn ids-btn--primary ids-btn--lg">
          <span>{translations.cta}</span>
          <ArrowRight size={20} style={{ transform: isHebrew ? 'rotate(180deg)' : undefined }} />
        </Link>
        <Link href={`/${locale}/glossary`} className="ids-btn ids-btn--secondary ids-btn--lg">
          <span>{translations.secondaryCta}</span>
        </Link>
      </motion.div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.5, delay: 0.5 }}
        style={{ marginTop: 40, display: 'flex', gap: 24, justifyContent: 'center', flexWrap: 'wrap', fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}
      >
        <TrustDot color="var(--pride-green)" label={translations.trustFree} />
        <TrustDot color="var(--pride-purple)" label={translations.trustNoSignup} />
        <TrustDot color="var(--pride-pink)" label={translations.trustPrivacy} />
      </motion.div>
    </section>
  );
}
