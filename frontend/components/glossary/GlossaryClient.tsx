'use client';

import { useState, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Search, BookOpen, Heart, Users, Sparkles, ExternalLink, ChevronDown } from 'lucide-react';
import { Badge, GradientIcon, SegmentedControl } from '@/components/ids';

export interface GlossaryTerm {
  term: string;
  definition: string;
  category: 'identity' | 'orientation' | 'expression' | 'concepts';
  note?: string;
  related?: string[];
}

interface GlossaryClientProps {
  terms: GlossaryTerm[];
  translations: {
    title: string;
    subtitle: string;
    searchPlaceholder: string;
    badge: string;
    categories: {
      all: string;
      identity: string;
      orientation: string;
      expression: string;
      concepts: string;
    };
    sourcesTitle: string;
    sourcesDesc: string;
    noResults: string;
    relatedTerms: string;
  };
  isHebrew?: boolean;
}

const categoryConfig: Record<
  GlossaryTerm['category'],
  { Icon: typeof Users; gradient: string; tint: string; border: string }
> = {
  identity: { Icon: Users, gradient: 'purple', tint: 'rgb(147 51 234 / 0.06)', border: 'rgb(147 51 234 / 0.18)' },
  orientation: { Icon: Heart, gradient: 'rose', tint: 'rgb(244 63 94 / 0.06)', border: 'rgb(244 63 94 / 0.18)' },
  expression: { Icon: Sparkles, gradient: 'amber', tint: 'rgb(245 158 11 / 0.07)', border: 'rgb(245 158 11 / 0.20)' },
  concepts: { Icon: BookOpen, gradient: 'teal', tint: 'rgb(20 184 166 / 0.06)', border: 'rgb(20 184 166 / 0.18)' },
};

const sources = [
  { name: 'Human Rights Campaign', url: 'https://www.hrc.org/resources/glossary-of-terms' },
  { name: 'PFLAG', url: 'https://pflag.org/glossary' },
  { name: 'The Trevor Project', url: 'https://www.thetrevorproject.org/resources/' },
  { name: 'GLAAD', url: 'https://www.glaad.org/reference' },
];

export default function GlossaryClient({ terms, translations }: GlossaryClientProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('all');
  const [expandedTerm, setExpandedTerm] = useState<string | null>(null);

  const filteredTerms = useMemo(() => {
    return terms.filter((term) => {
      const matchesSearch =
        searchQuery === '' ||
        term.term.toLowerCase().includes(searchQuery.toLowerCase()) ||
        term.definition.toLowerCase().includes(searchQuery.toLowerCase());
      const matchesCategory = selectedCategory === 'all' || term.category === selectedCategory;
      return matchesSearch && matchesCategory;
    });
  }, [terms, searchQuery, selectedCategory]);

  const categories = [
    { value: 'all', label: translations.categories.all },
    { value: 'identity', label: translations.categories.identity },
    { value: 'orientation', label: translations.categories.orientation },
    { value: 'expression', label: translations.categories.expression },
    { value: 'concepts', label: translations.categories.concepts },
  ];

  return (
    <div style={{ width: '100%', maxWidth: 900, minWidth: 0, margin: '0 auto', padding: '32px 24px 56px' }}>
      {/* Header */}
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} style={{ textAlign: 'center', marginBottom: 32 }}>
        <div style={{ marginBottom: 14 }}>
          <Badge tone="brand" icon={<BookOpen size={14} />}>{translations.badge}</Badge>
        </div>
        <h1 style={{ fontFamily: 'var(--font-heading)', fontWeight: 700, fontSize: 'var(--text-4xl)', color: 'var(--text-heading)', margin: '0 0 12px' }}>
          {translations.title}
        </h1>
        <p style={{ color: 'var(--text-muted)', maxWidth: 560, margin: '0 auto' }}>{translations.subtitle}</p>
      </motion.div>

      {/* Search */}
      <div style={{ maxWidth: 420, margin: '0 auto 18px', position: 'relative' }}>
        <span style={{ position: 'absolute', insetInlineStart: 16, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-faint)', pointerEvents: 'none' }}>
          <Search size={18} aria-hidden="true" />
        </span>
        <input
          type="text"
          aria-label={translations.searchPlaceholder}
          placeholder={translations.searchPlaceholder}
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          style={{
            width: '100%',
            boxSizing: 'border-box',
            padding: '12px 16px 12px 44px',
            paddingInlineStart: 44,
            borderRadius: 'var(--radius-xl)',
            border: '1px solid var(--border-subtle)',
            background: 'var(--surface-card)',
            fontFamily: 'var(--font-body)',
            fontSize: 'var(--text-sm)',
            color: 'var(--text-strong)',
          }}
        />
      </div>

      {/* Category filter — scrolls horizontally on mobile (5 chips overflow a
          phone width), centered from sm up. */}
      <div className="mb-7 flex justify-start overflow-x-auto pb-1 sm:justify-center [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        <SegmentedControl className="shrink-0" size="sm" value={selectedCategory} onChange={setSelectedCategory} options={categories} ariaLabel="Filter by category" />
      </div>

      {/* Terms grid */}
      <div className="grid gap-4 sm:grid-cols-2">
        <AnimatePresence mode="popLayout">
          {filteredTerms.length === 0 ? (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              style={{ gridColumn: '1 / -1', textAlign: 'center', padding: '48px 0' }}
            >
              <div style={{ fontSize: 40, marginBottom: 16 }}>🔍</div>
              <p style={{ color: 'var(--text-muted)' }}>{translations.noResults}</p>
            </motion.div>
          ) : (
            filteredTerms.map((term, idx) => {
              const config = categoryConfig[term.category];
              const { Icon } = config;
              const isExpanded = expandedTerm === term.term;

              return (
                <motion.div
                  key={term.term}
                  layout
                  initial={{ opacity: 0, y: 20 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, scale: 0.95 }}
                  transition={{ delay: idx * 0.03 }}
                  onClick={() => setExpandedTerm(isExpanded ? null : term.term)}
                  style={{
                    borderRadius: 'var(--radius-2xl)',
                    padding: 20,
                    cursor: 'pointer',
                    background: config.tint,
                    border: `1px solid ${config.border}`,
                    outline: isExpanded ? '2px solid var(--brand-ring)' : 'none',
                    transition: 'outline .15s',
                  }}
                >
                  <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
                    <GradientIcon gradient={config.gradient} size="sm">
                      <Icon size={20} />
                    </GradientIcon>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                        <h3 style={{ margin: 0, fontFamily: 'var(--font-heading)', fontWeight: 600, color: 'var(--text-heading)' }}>{term.term}</h3>
                        <ChevronDown
                          size={16}
                          style={{ color: 'var(--text-faint)', flex: 'none', transform: isExpanded ? 'rotate(180deg)' : 'none', transition: 'transform .2s' }}
                        />
                      </div>
                      <p
                        style={{
                          margin: '4px 0 0',
                          fontSize: 'var(--text-sm)',
                          color: 'var(--text-body)',
                          lineHeight: 'var(--leading-relaxed)',
                          ...(isExpanded
                            ? null
                            : { display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }),
                        }}
                      >
                        {term.definition}
                      </p>

                      <AnimatePresence>
                        {isExpanded && (
                          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2 }}>
                            {term.note && (
                              <p
                                style={{
                                  fontSize: 'var(--text-xs)',
                                  color: 'var(--text-muted)',
                                  marginTop: 12,
                                  fontStyle: 'italic',
                                  borderInlineStart: '2px solid var(--brand-ring)',
                                  paddingInlineStart: 12,
                                }}
                              >
                                {term.note}
                              </p>
                            )}
                            {term.related && term.related.length > 0 && (
                              <div style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border-subtle)', fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
                                {translations.relatedTerms}:{' '}
                                <span style={{ color: 'var(--brand)', fontWeight: 500 }}>{term.related.join(', ')}</span>
                              </div>
                            )}
                          </motion.div>
                        )}
                      </AnimatePresence>
                    </div>
                  </div>
                </motion.div>
              );
            })
          )}
        </AnimatePresence>
      </div>

      {/* Authoritative sources */}
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.3 }}
        style={{ marginTop: 40, padding: 24, borderRadius: 'var(--radius-2xl)', background: 'var(--surface-muted)', border: '1px solid var(--border-subtle)' }}
      >
        <h3 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '0 0 16px', fontFamily: 'var(--font-heading)', fontWeight: 600, color: 'var(--text-heading)' }}>
          <BookOpen size={18} style={{ color: 'var(--brand)' }} /> {translations.sourcesTitle}
        </h3>
        <div className="grid gap-3 sm:grid-cols-2">
          {sources.map((source) => (
            <a
              key={source.name}
              href={source.url}
              target="_blank"
              rel="noopener noreferrer"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '12px 16px',
                borderRadius: 'var(--radius-lg)',
                background: 'var(--surface-card)',
                border: '1px solid var(--border-subtle)',
                textDecoration: 'none',
                color: 'var(--text-body)',
                fontSize: 'var(--text-sm)',
                fontWeight: 500,
              }}
            >
              {source.name}
              <ExternalLink size={16} style={{ color: 'var(--text-faint)', marginInlineStart: 'auto' }} />
            </a>
          ))}
        </div>
        <p style={{ marginTop: 16, fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>{translations.sourcesDesc}</p>
      </motion.div>
    </div>
  );
}
