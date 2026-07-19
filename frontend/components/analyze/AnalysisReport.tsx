'use client';

import { useTranslations } from 'next-intl';
import {
  FileText, ChevronLeft, ChevronRight, Lock, Download, Share2, RotateCcw,
} from 'lucide-react';
import { Button } from '@/components/ids';
import type { Severity } from '@/components/SeverityBadge';

// PDF-styled report palette (mirrors lib/exportReport.ts so the on-screen
// report and the downloaded PDF read as the same document). These are
// intentionally hardcoded light-theme colors — the report mimics printed
// output regardless of the app's light/dark theme.
const SEVERITY_COLOR: Record<Severity, {
  border: string; pill_bg: string; pill_fg: string; bar: string; label: string;
}> = {
  outdated:              { border: 'rgb(14,165,233)',  pill_bg: 'rgb(224,242,254)', pill_fg: 'rgb(7,89,133)',   bar: 'rgb(56,189,248)',  label: 'rgb(2,132,199)' },
  biased:                { border: 'rgb(245,158,11)',  pill_bg: 'rgb(255,251,235)', pill_fg: 'rgb(120,53,15)',  bar: 'rgb(251,191,36)',  label: 'rgb(180,83,9)' },
  potentially_offensive: { border: 'rgb(249,115,22)',  pill_bg: 'rgb(255,237,213)', pill_fg: 'rgb(124,45,18)',  bar: 'rgb(251,146,60)',  label: 'rgb(194,65,9)' },
  factually_incorrect:   { border: 'rgb(239,68,68)',   pill_bg: 'rgb(254,226,226)', pill_fg: 'rgb(153,27,27)',  bar: 'rgb(248,113,113)', label: 'rgb(185,28,28)' },
};

const LLM_CAT_COLOR: Record<string, { pill_bg: string; pill_fg: string }> = {
  Medicalization:          { pill_bg: 'rgb(243,232,255)', pill_fg: 'rgb(107,33,168)' },
  Generalization:          { pill_bg: 'rgb(224,231,255)', pill_fg: 'rgb(67,56,202)' },
  'Demeaning Terminology': { pill_bg: 'rgb(255,228,230)', pill_fg: 'rgb(159,18,57)' },
};

const SEVERITY_ORDER: Severity[] = ['factually_incorrect', 'potentially_offensive', 'biased', 'outdated'];

export interface ReportFinding {
  phrase: string;
  severity: Severity;
  category?: string;
  explanation: string;
  suggestion?: string;
  references?: Array<{ label: string; url: string }>;
}

interface AnalysisReportProps {
  fileName: string;
  privateMode: boolean;
  score: number;
  flaggedChars?: number | null;
  totalChars?: number | null;
  totalIssues: number;
  wordCount: number;
  counts: Record<Severity, number>;
  results: ReportFinding[];
  isHebrew: boolean;
  selectedIndex: number | null;
  onBack: () => void;
  onDownload: () => void;
  onShareToForum?: () => void;
  onAnalyzeAnother: () => void;
  onFindingClick: (result: ReportFinding, index: number) => void;
}

const cardStyle: React.CSSProperties = {
  background: '#fff',
  borderRadius: 10,
  boxShadow: '2px 2px 0 rgb(233,228,250)',
  border: '1px solid rgb(233,228,250)',
};

export default function AnalysisReport({
  fileName, privateMode, score, flaggedChars, totalChars, totalIssues, wordCount, counts, results,
  isHebrew, selectedIndex, onBack, onDownload, onShareToForum, onAnalyzeAnother, onFindingClick,
}: AnalysisReportProps) {
  const t = useTranslations('analyzer');
  const sevLabel = (sev: Severity) => t(`summaryCard.${sev}`);
  const reportDate = new Date().toLocaleDateString('en-GB');
  const BackIcon = isHebrew ? ChevronRight : ChevronLeft;

  return (
    <div style={{ maxWidth: 1140, margin: '0 auto', padding: '20px 24px 48px' }}>
      {/* Header row */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 18 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <button
            onClick={onBack}
            aria-label={t('analyzeAnother')}
            style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 38, height: 38, borderRadius: 'var(--radius-lg)', border: 'none', background: 'transparent', color: 'var(--text-body)', cursor: 'pointer' }}
          >
            <BackIcon width={20} height={20} />
          </button>
          <div>
            <h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, fontFamily: 'var(--font-heading)', fontWeight: 600, fontSize: 'var(--text-base)', color: 'var(--text-heading)' }}>
              <FileText width={16} height={16} style={{ color: 'var(--brand)', flex: 'none' }} />
              <span style={{ maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{fileName}</span>
              {privateMode && (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, padding: '2px 8px', fontSize: 'var(--text-xs)', borderRadius: 999, background: 'var(--brand-soft)', color: 'var(--brand)' }}>
                  <Lock width={12} height={12} /> {t('privateMode.badge')}
                </span>
              )}
            </h2>
            <p style={{ margin: '2px 0 0', fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
              {totalIssues} {totalIssues === 1 ? t('issueFound') : t('issuesFoundPlural')}
            </p>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <Button variant="ghost" size="sm" leadingIcon={<Download width={16} height={16} />} onClick={onDownload}>
            {t('exportReport')}
          </Button>
          {onShareToForum && (
            <Button variant="ghost" size="sm" leadingIcon={<Share2 width={16} height={16} />} onClick={onShareToForum}>
              Share to Forum
            </Button>
          )}
          <Button variant="ghost" size="sm" leadingIcon={<RotateCcw width={16} height={16} />} onClick={onAnalyzeAnother}>
            {t('analyzeAnother')}
          </Button>
        </div>
      </div>

      {/* PDF-styled report body */}
      <div style={{
        background: 'linear-gradient(to bottom, rgb(248,246,255), #fff 55%)',
        color: '#1e293b', borderRadius: 'var(--radius-xl)', boxShadow: 'var(--shadow-md)',
        border: '1px solid var(--border-subtle)', overflow: 'hidden',
      }}>
        <div style={{ height: 5, background: 'rgb(88,28,135)' }} />
        <div style={{ padding: '28px 40px' }} dir={isHebrew ? 'rtl' : 'ltr'}>
          {/* report title */}
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'baseline', justifyContent: 'space-between', gap: 8, marginBottom: 18 }}>
            <h1 style={{ margin: 0, fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: 22, letterSpacing: '0.02em', color: 'rgb(88,28,135)', textTransform: 'uppercase' }}>
              {t('findingsPanel')}
            </h1>
            <span style={{ fontSize: 12, color: 'rgb(148,163,184)' }}>{fileName} - {reportDate}</span>
          </div>

          {/* score card */}
          <div style={{ ...cardStyle, padding: '16px 20px', marginBottom: 14, display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 16 }}>
            <div>
              <p style={{ fontSize: 10, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'rgb(148,163,184)', fontWeight: 600, margin: '0 0 6px' }}>{t('summaryCard.score')}</p>
              {/* Neutral presentation: black number, no band label — the
                  clean-text % and the findings carry the meaning. */}
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 4 }}>
                <span style={{ fontFamily: 'var(--font-heading)', fontWeight: 900, fontSize: 44, lineHeight: 1, color: '#0f172a' }}>{Math.floor(score)}</span>
                <span style={{ color: 'rgb(71,85,105)', fontSize: 16 }}>%</span>
              </div>
              <p style={{ fontSize: 12, color: 'rgb(71,85,105)', margin: '4px 0 2px' }}>{t('summaryCard.cleanTextDesc')}</p>
              {flaggedChars != null && totalChars != null && totalChars > 0 && (
                <p style={{ fontSize: 11, color: 'rgb(148,163,184)', margin: 0, fontVariantNumeric: 'tabular-nums' }}>
                  {t('summaryCard.charsFlagged', { flagged: flaggedChars.toLocaleString(), total: totalChars.toLocaleString() })}
                </p>
              )}
            </div>
            <div style={{ display: 'flex', gap: 10 }}>
              <MiniStat value={totalIssues} label={t('summaryCard.totalIssues')} />
              <MiniStat value={wordCount} label={t('summaryCard.wordCount')} />
            </div>
          </div>

          {/* category breakdown */}
          <div style={{ ...cardStyle, padding: '16px 20px', marginBottom: 20 }}>
            <h3 style={{ margin: '0 0 12px', fontSize: 13, fontWeight: 700, color: '#0f172a' }}>{t('summaryCard.categories')}</h3>
            {/* Plain counters — percentages over a handful of findings are
                noise, and the counts are the honest, useful number. */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {SEVERITY_ORDER.map((sev) => {
                const cols = SEVERITY_COLOR[sev];
                const c = counts[sev] || 0;
                return (
                  <div key={sev} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <span style={{ width: 8, height: 8, borderRadius: 999, background: cols.bar, flex: 'none' }} />
                      <span style={{ fontSize: 11, fontWeight: 700, color: cols.label }}>{sevLabel(sev)}</span>
                    </span>
                    <span style={{ fontSize: 11, fontWeight: 700, color: 'rgb(71,85,105)', fontVariantNumeric: 'tabular-nums' }}>{c}</span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* document reference */}
          <h3 style={{ margin: '0 0 10px', fontSize: 13, fontWeight: 700, color: '#0f172a' }}>Document</h3>
          <div style={{ ...cardStyle, padding: '16px 18px', marginBottom: 20, display: 'flex', alignItems: 'center', gap: 14 }}>
            <span style={{ width: 52, height: 64, flex: 'none', borderRadius: 6, background: 'linear-gradient(160deg, rgb(243,232,255), rgb(224,231,255))', border: '1px solid rgb(233,228,250)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <FileText width={22} height={22} style={{ color: 'rgb(124,58,237)' }} />
            </span>
            <div style={{ flex: 1, minWidth: 0 }}>
              <p style={{ margin: '0 0 2px', fontSize: 13.5, fontWeight: 700, color: '#0f172a', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{fileName}</p>
              <p style={{ margin: 0, fontSize: 11.5, color: 'rgb(148,163,184)' }}>{wordCount.toLocaleString()} {t('summaryCard.wordCount').toLowerCase()}</p>
            </div>
          </div>

          {/* findings header */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15, fontWeight: 800, color: 'rgb(88,28,135)' }}>{t('findingsPanel')}</h3>
            <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', minWidth: 20, height: 20, padding: '0 6px', borderRadius: 999, background: 'rgb(124,58,237)', color: '#fff', fontSize: 11, fontWeight: 700 }}>{totalIssues}</span>
          </div>

          {/* finding cards */}
          {results.length === 0 ? (
            <div style={{ ...cardStyle, padding: '20px', textAlign: 'center', color: 'rgb(71,85,105)', fontSize: 13 }}>
              {t('noIssuesFound')}
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {results.map((f, i) => {
                const cols = SEVERITY_COLOR[f.severity];
                const catCols = f.category ? LLM_CAT_COLOR[f.category] : undefined;
                return (
                  <button
                    key={i}
                    type="button"
                    onClick={() => onFindingClick(f, i)}
                    style={{
                      cursor: 'pointer', display: 'flex', textAlign: 'start', padding: 0, ...cardStyle, borderRadius: 8,
                      outline: selectedIndex === i ? '2px solid var(--brand-ring)' : 'none', overflow: 'hidden',
                    }}
                  >
                    <div style={{ width: 4, background: cols.border, flex: 'none' }} />
                    <div style={{ flex: 1, padding: '12px 14px', minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
                        <p style={{ margin: 0, flex: 1, minWidth: 0, fontSize: 13, fontWeight: 700, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          <span style={{ fontSize: 10, fontWeight: 400, color: 'rgb(148,163,184)' }}>#{i + 1}</span> &ldquo;{f.phrase}&rdquo;
                        </p>
                        <div style={{ display: 'flex', gap: 4, flex: 'none' }}>
                          {catCols && <span style={{ fontSize: 9.5, fontWeight: 600, padding: '2px 7px', borderRadius: 999, background: catCols.pill_bg, color: catCols.pill_fg, whiteSpace: 'nowrap' }}>{f.category}</span>}
                          <span style={{ fontSize: 9.5, fontWeight: 600, padding: '2px 7px', borderRadius: 999, background: cols.pill_bg, color: cols.pill_fg, whiteSpace: 'nowrap' }}>{sevLabel(f.severity)}</span>
                        </div>
                      </div>
                      {f.explanation && <p style={{ margin: '0 0 4px', fontSize: 12.5, color: '#0f172a', lineHeight: 1.55, fontFamily: 'Georgia, serif' }}>{f.explanation}</p>}
                      {f.suggestion && <p style={{ margin: 0, fontSize: 12.5, color: 'rgb(124,58,237)', fontStyle: 'italic', fontFamily: 'Georgia, serif' }}>{t('suggestedFix')} {f.suggestion}</p>}
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {/* footer */}
          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 26, paddingTop: 12, borderTop: '1px solid rgb(233,228,250)', fontSize: 10.5, color: 'rgb(148,163,184)' }}>
            <span>Achva LGBTQ+ Student Organization</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function MiniStat({ value, label }: { value: number; label: string }) {
  return (
    <div style={{ textAlign: 'center', minWidth: 78, background: 'rgb(248,250,252)', borderRadius: 8, padding: '8px 10px' }}>
      <p style={{ margin: 0, fontFamily: 'var(--font-heading)', fontWeight: 900, fontSize: 20, lineHeight: 1, color: '#0f172a' }}>{value.toLocaleString()}</p>
      <p style={{ margin: '2px 0 0', fontSize: 9.5, color: 'rgb(148,163,184)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>{label}</p>
    </div>
  );
}
