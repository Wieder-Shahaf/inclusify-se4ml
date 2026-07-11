'use client';

import { motion } from 'framer-motion';
import { Brain, Globe, AlertTriangle, FileDown, BookOpen, ShieldCheck } from 'lucide-react';
import { FeatureCard, type FeatureTint } from '@/components/ids';

interface Feature {
  key: string;
  title: string;
  description: string;
}

interface FeaturesGridProps {
  features: Feature[];
  translations: {
    title: string;
    subtitle: string;
  };
}

const featureConfig: Record<string, { Icon: typeof Brain; gradient: string; tint: FeatureTint }> = {
  smartDetection: { Icon: Brain, gradient: 'purple', tint: 'purple' },
  bilingualSupport: { Icon: Globe, gradient: 'blue', tint: 'blue' },
  gradedAlerts: { Icon: AlertTriangle, gradient: 'amber', tint: 'amber' },
  exportableReports: { Icon: FileDown, gradient: 'green', tint: 'green' },
  educationalResources: { Icon: BookOpen, gradient: 'rose', tint: 'rose' },
  privacyFirst: { Icon: ShieldCheck, gradient: 'brand', tint: 'purple' },
};

export default function FeaturesGrid({ features, translations }: FeaturesGridProps) {
  return (
    <section style={{ maxWidth: 900, margin: '0 auto', padding: '48px 16px' }}>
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

      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {features.map((feature, idx) => {
          const cfg = featureConfig[feature.key] ?? { Icon: Brain, gradient: 'brand', tint: 'neutral' as FeatureTint };
          const { Icon } = cfg;
          return (
            <motion.div
              key={feature.key}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.4, delay: idx * 0.05 }}
            >
              <FeatureCard
                icon={<Icon size={24} />}
                gradient={cfg.gradient}
                tint={cfg.tint}
                title={feature.title}
                description={feature.description}
              />
            </motion.div>
          );
        })}
      </div>
    </section>
  );
}
