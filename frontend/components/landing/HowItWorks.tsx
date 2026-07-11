'use client';

import { motion } from 'framer-motion';
import { Upload, ScanSearch, FileCheck } from 'lucide-react';
import { GradientIcon } from '@/components/ids';

interface HowItWorksProps {
  isHebrew: boolean;
  translations: {
    title: string;
    subtitle: string;
    step1Title: string;
    step1Desc: string;
    step2Title: string;
    step2Desc: string;
    step3Title: string;
    step3Desc: string;
  };
}

export default function HowItWorks({ isHebrew, translations }: HowItWorksProps) {
  const steps = [
    { Icon: Upload, gradient: 'step1', title: translations.step1Title, description: translations.step1Desc },
    { Icon: ScanSearch, gradient: 'step2', title: translations.step2Title, description: translations.step2Desc },
    { Icon: FileCheck, gradient: 'step3', title: translations.step3Title, description: translations.step3Desc },
  ];

  // Reverse order for RTL (gradient + number travel with their step)
  const displaySteps = isHebrew ? [...steps].reverse() : steps;

  return (
    <section style={{ maxWidth: 900, margin: '0 auto', padding: '32px 16px' }}>
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5 }}
        style={{ textAlign: 'center', marginBottom: 40 }}
      >
        <h2 style={{ fontFamily: 'var(--font-heading)', fontWeight: 700, fontSize: 'var(--text-3xl)', color: 'var(--text-heading)', margin: '0 0 8px' }}>
          {translations.title}
        </h2>
        <p style={{ color: 'var(--text-muted)', maxWidth: 560, margin: '0 auto' }}>{translations.subtitle}</p>
      </motion.div>

      <div className="grid md:grid-cols-3 gap-6" style={{ position: 'relative' }}>
        <div
          className="hidden md:block"
          style={{
            position: 'absolute',
            top: 32,
            left: '16.6%',
            right: '16.6%',
            height: 2,
            background: isHebrew
              ? 'linear-gradient(to right, var(--pride-orange), var(--pride-pink), var(--pride-purple))'
              : 'linear-gradient(to right, var(--pride-purple), var(--pride-pink), var(--pride-orange))',
            opacity: 0.2,
          }}
        />
        {displaySteps.map((s, idx) => {
          const { Icon } = s;
          const stepNumber = isHebrew ? 3 - idx : idx + 1;
          return (
            <motion.div
              key={idx}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.5, delay: idx * 0.1 }}
              style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center' }}
            >
              <div style={{ position: 'relative', marginBottom: 16 }}>
                <GradientIcon gradient={s.gradient} size="lg">
                  <Icon size={30} />
                </GradientIcon>
                <span
                  style={{
                    position: 'absolute',
                    top: -8,
                    right: -8,
                    width: 24,
                    height: 24,
                    borderRadius: 999,
                    background: 'var(--surface-card)',
                    border: '2px solid var(--brand)',
                    color: 'var(--brand)',
                    fontWeight: 700,
                    fontSize: 12,
                    display: 'grid',
                    placeItems: 'center',
                  }}
                >
                  {stepNumber}
                </span>
              </div>
              <h3 style={{ fontFamily: 'var(--font-heading)', fontWeight: 600, fontSize: 'var(--text-lg)', color: 'var(--text-heading)', margin: '0 0 8px' }}>
                {s.title}
              </h3>
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-muted)', lineHeight: 'var(--leading-relaxed)', margin: 0 }}>{s.description}</p>
            </motion.div>
          );
        })}
      </div>
    </section>
  );
}
