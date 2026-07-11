'use client';

import { motion } from 'framer-motion';
import Link from 'next/link';
import { ArrowRight, FileText, Shield, Zap } from 'lucide-react';

interface CTASectionProps {
  locale: string;
  translations: {
    title: string;
    subtitle: string;
    formats: string;
    instant: string;
    private: string;
    cta: string;
  };
}

function TrustItem({ icon, label }: { icon: React.ReactNode; label: string }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
      {icon}
      {label}
    </span>
  );
}

export default function CTASection({ locale, translations }: CTASectionProps) {
  const isHebrew = locale === 'he';

  return (
    <section style={{ maxWidth: 780, margin: '0 auto', padding: '32px 16px 64px' }}>
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5 }}
        style={{ position: 'relative', overflow: 'hidden', borderRadius: 'var(--radius-3xl)', background: 'var(--gradient-cta)', padding: '48px 40px', textAlign: 'center' }}
      >
        <div style={{ position: 'absolute', top: -40, left: '25%', width: 200, height: 200, background: 'rgb(255 255 255 / 0.2)', borderRadius: 999, filter: 'blur(48px)' }} />

        <h2 style={{ fontFamily: 'var(--font-heading)', fontWeight: 700, fontSize: 'var(--text-4xl)', color: '#fff', margin: '0 0 16px', position: 'relative' }}>
          {translations.title}
        </h2>
        <p style={{ color: 'rgb(255 255 255 / 0.85)', fontSize: 'var(--text-lg)', maxWidth: 520, margin: '0 auto 28px', position: 'relative' }}>
          {translations.subtitle}
        </p>

        <div style={{ display: 'flex', gap: 24, justifyContent: 'center', flexWrap: 'wrap', marginBottom: 28, color: 'rgb(255 255 255 / 0.9)', fontSize: 'var(--text-sm)', position: 'relative' }}>
          <TrustItem icon={<FileText size={16} />} label={translations.formats} />
          <TrustItem icon={<Zap size={16} />} label={translations.instant} />
          <TrustItem icon={<Shield size={16} />} label={translations.private} />
        </div>

        <div style={{ position: 'relative' }}>
          <Link href={`/${locale}/analyze`} className="ids-btn ids-btn--on-brand ids-btn--lg">
            <span>{translations.cta}</span>
            <ArrowRight size={20} style={{ transform: isHebrew ? 'rotate(180deg)' : undefined }} />
          </Link>
        </div>
      </motion.div>
    </section>
  );
}
