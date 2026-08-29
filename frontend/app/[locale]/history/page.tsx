'use client';

import { useState, useCallback, useEffect, useRef } from 'react';
import { useParams } from 'next/navigation';
import useSWR from 'swr';
import { toast } from 'sonner';
import {
  getHistory,
  getMyDocuments,
  getAnalysisDetail,
  deleteAnalysis,
  deleteDocument,
  reanalyzeDocument,
  cancelDocument,
  downloadReportPdf,
  safeHttpUrl,
  type HistoryEntry,
  type MyDocument,
  type MyDocumentsResponse,
  type AnalysisDetail,
  type FindingDetail,
} from '@/lib/api/client';
import { useConfig } from '@/hooks/useConfig';
import { MY_DOCUMENTS_KEY, MY_HISTORY_KEY } from '@/lib/myAnalyses';
import {
  Clock, Loader2, BookOpen, Globe, Trash2, X, ChevronDown, ChevronUp,
  CheckCircle2, FileText, TrendingUp, AlertTriangle, RotateCcw, History, Download, MessageSquarePlus,
} from 'lucide-react';
import ConfirmDialog from '@/components/ConfirmDialog';
import ContactModal from '@/components/ContactModal';
import { FindingFeedback } from '@/components/FindingFeedback';
import { exportReport, dataUriToPdfBlob } from '@/lib/exportReport';
import { uploadReportPdf } from '@/lib/api/client';
import type { Severity } from '@/components/SeverityBadge';

// ── helpers ────────────────────────────────────────────────────────────────

// Scores are the backend-stored clean-text % (see lib/score.ts), displayed
// neutrally — no color coding or qualitative band labels. Runs that predate
// the score column have null — shown as a dash, never recomputed with a
// different formula.

function formatDate(iso: string | null, locale: string): string {
  if (!iso) return locale === 'he' ? 'לא ידוע' : 'Unknown';
  // Include the time so a fresh analysis is visibly newer than earlier
  // same-day runs (dates alone made new entries look stale).
  return new Date(iso).toLocaleString(locale === 'he' ? 'he-IL' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function severityColor(sev: string) {
  if (sev === 'high') return { dot: 'bg-red-400', text: 'text-red-600 dark:text-red-400', badge: 'bg-red-100 dark:bg-red-900/30 text-red-700 dark:text-red-300' };
  if (sev === 'medium') return { dot: 'bg-amber-400', text: 'text-amber-600 dark:text-amber-400', badge: 'bg-amber-100 dark:bg-amber-900/30 text-amber-700 dark:text-amber-300' };
  return { dot: 'bg-blue-400', text: 'text-blue-600 dark:text-blue-400', badge: 'bg-blue-100 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300' };
}

// The joined lifecycle status a row displays.
type RowStatus = 'completed' | 'failed' | 'running' | 'queued' | 'cancelled';

interface Row {
  doc: MyDocument;
  status: RowStatus;
  entry: HistoryEntry | undefined;
  runId: string | null;
  findingsCount: number;
  score: number | null;
}

function docLabel(doc: MyDocument, locale: string): string {
  return doc.title || doc.filename || (locale === 'he' ? 'טקסט ללא שם' : 'Untitled text');
}

// Rebuild exportReport inputs from a stored run's detail — used to generate a
// report for queue-processed runs, which never pass through the analyze
// results page (so no PDF was auto-stored at analysis time).
// findings.category holds the LLM bias pattern (Medicalization/…), not the
// severity class; the 4-way class is reverse-mapped from the stored DB grade.
const DB_GRADE_TO_CLASS: Record<FindingDetail['severity'], Severity> = {
  high: 'potentially_offensive',
  medium: 'biased',
  low: 'outdated',
};

function reportInputsFromDetail(detail: AnalysisDetail) {
  const results = detail.findings.map((f) => ({
    phrase: f.excerpt ?? '',
    severity: DB_GRADE_TO_CLASS[f.severity] ?? 'biased',
    category: f.category || undefined,
    explanation: f.explanation ?? '',
    suggestion: f.suggestion ?? undefined,
    references: f.citation ? [{ label: f.citation.name, url: safeHttpUrl(f.citation.url) }] : undefined,
  }));
  const counts: Record<Severity, number> = {
    outdated: 0, biased: 0, potentially_offensive: 0, factually_incorrect: 0,
  };
  for (const r of results) counts[r.severity] += 1;
  return {
    analysis: {
      text: detail.text ?? '',
      annotations: [],
      results,
      counts,
      summary: { totalIssues: results.length, score: detail.score ?? 100, recommendations: [] },
    },
    results,
    counts,
  };
}

// ── Polymorphic leading visual ───────────────────────────────────────────────

function ScoreRing({ score, size = 56 }: { score: number | null; size?: number }) {
  const r = size * 0.39;
  const circ = 2 * Math.PI * r;
  const dash = ((score ?? 0) / 100) * circ;
  const cx = size / 2;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" viewBox={`0 0 ${size} ${size}`}>
        <circle cx={cx} cy={cx} r={r} fill="none" stroke="var(--border-subtle)" strokeWidth="5" />
        <circle cx={cx} cy={cx} r={r} fill="none" stroke="var(--text-faint)" strokeWidth="5"
          strokeDasharray={`${dash} ${circ}`} strokeLinecap="round" />
      </svg>
      <span className="absolute inset-0 grid place-items-center font-bold"
        style={{ color: 'var(--text-heading)', fontSize: size < 50 ? 10 : 12 }}>
        {score != null ? `${Math.floor(score)}%` : '—'}
      </span>
    </div>
  );
}

function StatusGlyph({ status, size = 56 }: { status: RowStatus; size?: number }) {
  const failed = status === 'failed';
  const running = status === 'running';
  const cancelled = status === 'cancelled';
  return (
    <span className="shrink-0 grid place-items-center rounded-full"
      style={{
        width: size, height: size,
        background: failed ? 'var(--status-danger-bg)' : cancelled ? 'var(--status-warning-bg)' : 'var(--surface-sunken)',
      }}>
      {failed
        ? <X size={size * 0.4} style={{ color: 'var(--status-danger)' }} />
        : cancelled
        ? <X size={size * 0.4} style={{ color: 'var(--status-warning)' }} />
        : <Clock size={size * 0.4} className={running ? 'animate-pulse' : ''} style={{ color: 'var(--text-muted)' }} />}
    </span>
  );
}

const STATUS_PILL: Record<RowStatus, { en: string; he: string; bg: string; fg: string }> = {
  completed: { en: 'Completed', he: 'הושלם', bg: 'var(--status-success-bg)', fg: 'var(--status-success)' },
  failed: { en: 'Failed', he: 'נכשל', bg: 'var(--status-danger-bg)', fg: 'var(--status-danger)' },
  running: { en: 'Running', he: 'בעיבוד', bg: 'rgb(14 165 233 / 0.12)', fg: '#0284c7' },
  queued: { en: 'In Queue', he: 'בתור', bg: 'var(--surface-sunken)', fg: 'var(--text-muted)' },
  cancelled: { en: 'Cancelled', he: 'בוטל', bg: 'var(--status-warning-bg)', fg: 'var(--status-warning)' },
};

function StatusPill({ status, locale }: { status: RowStatus; locale: string }) {
  const m = STATUS_PILL[status];
  return (
    <span style={{
      fontSize: 'var(--text-xs)', fontWeight: 600, padding: '2px 10px',
      borderRadius: 999, background: m.bg, color: m.fg,
    }}>{locale === 'he' ? m.he : m.en}</span>
  );
}

// ── Finding row + detail modal (unchanged report view) ───────────────────────

function FindingRow({ finding, locale, runId, vote, onVote }: {
  finding: FindingDetail;
  locale: string;
  runId: string;
  vote: 'up' | 'down' | undefined;
  onVote: (findingId: string, vote: 'up' | 'down') => void;
}) {
  const [open, setOpen] = useState(false);
  const isHe = locale === 'he';
  const col = severityColor(finding.severity);
  const sevLabel = finding.severity === 'high'
    ? (isHe ? 'גבוה' : 'High')
    : finding.severity === 'medium'
    ? (isHe ? 'בינוני' : 'Medium')
    : (isHe ? 'נמוך' : 'Low');
  const citationUrl = finding.citation ? safeHttpUrl(finding.citation.url) : '';

  return (
    <div className="border border-slate-100 dark:border-slate-800 rounded-lg overflow-hidden">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-start gap-3 p-3 text-left hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
      >
        <span className={`mt-1 inline-block w-2 h-2 rounded-full shrink-0 ${col.dot}`} />
        <div className="flex-1 min-w-0">
          {finding.excerpt && (
            <p className="text-sm font-medium text-slate-800 dark:text-slate-100 truncate">
              &ldquo;{finding.excerpt}&rdquo;
            </p>
          )}
          <div className="flex items-center gap-2 mt-0.5">
            <span className={`text-xs font-medium px-1.5 py-0.5 rounded-full ${col.badge}`}>{sevLabel}</span>
            {finding.category && <span className="text-xs text-slate-400">{finding.category}</span>}
          </div>
        </div>
        {open ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />}
      </button>
      {open && (
        <div className="px-4 pb-3 space-y-2 border-t border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/20 pt-2">
          {finding.explanation && (
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{finding.explanation}</p>
          )}
          {finding.suggestion && (
            <div className="flex items-start gap-2 p-2 rounded-lg bg-green-50 dark:bg-green-950/30 border border-green-100 dark:border-green-900/40">
              <span className="text-xs font-semibold text-green-700 dark:text-green-400 shrink-0">
                {isHe ? 'הצעה:' : 'Suggestion:'}
              </span>
              <span className="text-xs text-green-700 dark:text-green-300">{finding.suggestion}</span>
            </div>
          )}
          {finding.citation ? (
            citationUrl ? (
              <a href={citationUrl} target="_blank" rel="noreferrer" className="block text-[11px] text-pride-purple hover:underline">
                {isHe ? 'מקור: ' : 'Source: '}{finding.citation.name}
              </a>
            ) : (
              <p className="text-[11px] text-slate-500">{isHe ? 'מקור: ' : 'Source: '}{finding.citation.name}</p>
            )
          ) : (
            <p className="text-[11px] italic text-slate-400">{isHe ? 'לא מאומת — ללא מקור' : 'Unverified — no citation'}</p>
          )}
          <FindingFeedback
            finding={finding}
            runId={runId}
            vote={vote}
            onVote={onVote}
            isHe={isHe}
          />
        </div>
      )}
    </div>
  );
}

function DetailModal({ runId, locale, onClose }: { runId: string; locale: string; onClose: () => void }) {
  const isHe = locale === 'he';
  const [detail, setDetail] = useState<AnalysisDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  // Votes live at the modal level rather than inside FindingRow: collapsing and
  // re-expanding a row must not hand out a second vote for one already sent.
  const [votes, setVotes] = useState<Record<string, 'up' | 'down'>>({});
  const handleVote = useCallback((findingId: string, vote: 'up' | 'down') => {
    setVotes(prev => ({ ...prev, [findingId]: vote }));
  }, []);

  useEffect(() => {
    getAnalysisDetail(runId)
      .then(d => {
        setDetail(d);
        // Seed from the server so a re-opened analysis shows the votes this
        // user already cast, rather than offering them a fresh vote on
        // something they've rated before.
        setVotes(
          Object.fromEntries(
            d.findings
              .filter(f => f.my_vote === 'up' || f.my_vote === 'down')
              .map(f => [f.finding_id, f.my_vote as 'up' | 'down'])
          )
        );
      })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, [runId]);

  const score = detail ? detail.score : null;
  const label = detail ? docLabel(detail as unknown as MyDocument, locale) : '';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-sm" onClick={onClose}>
      <div className="relative w-full max-w-xl bg-white dark:bg-slate-900 rounded-2xl shadow-2xl flex flex-col max-h-[85vh]" onClick={e => e.stopPropagation()}>
        <div className="flex items-center gap-3 p-5 border-b border-slate-100 dark:border-slate-800 shrink-0">
          {detail && <ScoreRing score={score} size={48} />}
          <div className="flex-1 min-w-0">
            <h2 className="font-bold text-slate-900 dark:text-slate-100 truncate text-base">
              {label || (isHe ? 'טוען...' : 'Loading...')}
            </h2>
            {detail && (
              <div className="flex flex-wrap items-center gap-2 mt-0.5">
                <span className="text-xs text-slate-500 flex items-center gap-1">
                  <Clock className="w-3 h-3" />{formatDate(detail.analyzed_at, locale)}
                </span>
                {detail.page_count != null && detail.page_count > 0 && (
                  <span className="text-xs text-slate-500 flex items-center gap-1">
                    <BookOpen className="w-3 h-3" />{detail.page_count} {isHe ? 'עמ׳' : 'pp.'}
                  </span>
                )}
                {detail.language && (
                  <span className="text-xs text-slate-500 uppercase flex items-center gap-1">
                    <Globe className="w-3 h-3" />{detail.language}
                  </span>
                )}
              </div>
            )}
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 transition-colors shrink-0">
            <X className="w-5 h-5" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {loading && (
            <div className="flex justify-center py-10"><Loader2 className="w-7 h-7 animate-spin text-pride-purple" /></div>
          )}
          {error && (
            <p className="text-center text-red-500 text-sm py-10">{isHe ? 'שגיאה בטעינת הניתוח' : 'Failed to load analysis'}</p>
          )}
          {detail && !loading && (
            detail.findings.length === 0 ? (
              <div className="flex flex-col items-center py-8 text-center">
                <CheckCircle2 className="w-12 h-12 text-green-500 mb-3" />
                <p className="font-semibold text-green-600 dark:text-green-400">{isHe ? 'לא נמצאו בעיות' : 'No issues found'}</p>
                <p className="text-xs text-slate-500 mt-1">{isHe ? 'המסמך עבר ניתוח בהצלחה ללא ממצאים' : 'Document passed analysis with no flagged language'}</p>
              </div>
            ) : (
              <>
                <p className="text-xs font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wide">
                  {isHe ? `${detail.findings.length} ממצאים` : `${detail.findings.length} findings`}
                </p>
                {detail.findings.map(f => (
                  <FindingRow
                    key={f.finding_id}
                    finding={f}
                    locale={locale}
                    runId={runId}
                    vote={votes[f.finding_id]}
                    onVote={handleVote}
                  />
                ))}
              </>
            )
          )}
        </div>
      </div>
    </div>
  );
}

// ── KPI card + severity bar (kit-styled) ─────────────────────────────────────

function Kpi({ icon, label, value, sub, tint, fg }: {
  icon: React.ReactNode; label: string; value: number | string; sub?: string; tint: string; fg: string;
}) {
  return (
    <div style={{
      borderRadius: 'var(--radius-xl)', border: '1px solid var(--border-subtle)',
      background: 'var(--surface-card)', padding: 16, display: 'flex', gap: 10, alignItems: 'flex-start',
    }}>
      <span style={{ padding: 8, borderRadius: 'var(--radius-md)', background: tint, flex: 'none', color: fg }}>{icon}</span>
      <div>
        <p style={{ margin: 0, fontSize: 10, textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--text-faint)', fontWeight: 600 }}>{label}</p>
        <p style={{ margin: '2px 0 0', fontWeight: 700, fontSize: 'var(--text-xl)', color: 'var(--text-heading)' }}>{value}</p>
        {sub && <p style={{ margin: 0, fontSize: 10, color: 'var(--text-faint)' }}>{sub}</p>}
      </div>
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────

const POLL_MS = 3000;
const NON_TERMINAL = new Set(['queued', 'running']);

function hasActiveJob(data: MyDocumentsResponse | undefined): boolean {
  return (data?.documents ?? []).some((d) => d.status != null && NON_TERMINAL.has(d.status));
}

export default function MyAnalysesPage() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const config = useConfig();

  const docsSwr = useSWR(MY_DOCUMENTS_KEY, getMyDocuments, {
    revalidateOnFocus: false,
    refreshInterval: (latest) => (hasActiveJob(latest) ? POLL_MS : 0),
  });
  // Poll history on the docs cadence while jobs are active: queued runs land
  // in history (score, findings) the moment the worker finishes — without
  // this, a live-completing row showed a dash until the page was reloaded.
  const historySwr = useSWR(MY_HISTORY_KEY, () => getHistory(200, 0), {
    revalidateOnFocus: false,
    refreshInterval: hasActiveJob(docsSwr.data) ? POLL_MS : 0,
  });
  // One final refetch when the last active job completes (the docs poll can
  // see 'done' after history's last scheduled tick already fired).
  const jobsActive = hasActiveJob(docsSwr.data);
  const wasActive = useRef(false);
  const mutateHistory = historySwr.mutate;
  useEffect(() => {
    if (wasActive.current && !jobsActive) mutateHistory();
    wasActive.current = jobsActive;
  }, [jobsActive, mutateHistory]);

  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  // Review request: the row being sent, its already-rendered report, and which
  // row is currently rendering one (the PDF can take a moment to rebuild).
  const [reviewRow, setReviewRow] = useState<Row | null>(null);
  const [reviewBlob, setReviewBlob] = useState<Blob | null>(null);
  const [preparingReview, setPreparingReview] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Row | null>(null);
  const [pendingCancel, setPendingCancel] = useState<Row | null>(null);

  const refresh = useCallback(() => {
    docsSwr.mutate();
    historySwr.mutate();
  }, [docsSwr, historySwr]);

  const handleDelete = useCallback(async (runId: string) => {
    try {
      await deleteAnalysis(runId);
    } catch { /* silent — refresh restores truth */ }
    refresh();
  }, [refresh]);

  // Hard-delete a whole document now (cancelled docs have no run to soft-delete).
  const handleDeleteDoc = useCallback(async (documentId: string) => {
    try {
      await deleteDocument(documentId);
    } catch { /* silent — refresh restores truth */ }
    refresh();
  }, [refresh]);

  const handleReanalyze = useCallback(async (documentId: string) => {
    try {
      await reanalyzeDocument(documentId);
    } catch { /* silent */ }
    refresh();
  }, [refresh]);

  const handleCancel = useCallback(async (documentId: string) => {
    try {
      await cancelDocument(documentId);
    } catch { /* silent */ }
    refresh();
  }, [refresh]);

  // Download the stored report; when none exists (queue-processed runs never
  // rendered the analyze page, so nothing was auto-stored) generate it now
  // from the run detail, save it, and store it for the next download.
  // The row's report PDF: the stored one when there is one, otherwise rebuilt
  // from the run's detail. Shared by Download and Request review so the report
  // a reviewer receives is byte-identical to the one the user downloaded —
  // rebuilding it separately would risk two different PDFs for one run.
  const getReportBlob = useCallback(async (row: Row): Promise<Blob> => {
    if (!row.runId) throw new Error('no run');
    try {
      return await downloadReportPdf(row.runId);
    } catch {
      const detail = await getAnalysisDetail(row.runId, { includeText: true });
      const { analysis, results, counts } = reportInputsFromDetail(detail);
      const dataUri = await exportReport(analysis, {
        fileName: docLabel(row.doc, locale),
        locale,
        returnBase64: true,
        filteredResults: results,
        displayScore: detail.score ?? 100,
        displayCounts: counts,
      });
      const pdf = dataUriToPdfBlob(dataUri);
      if (!pdf) throw new Error('report generation failed');
      // Best-effort cache so the next fetch is a plain download.
      uploadReportPdf(row.runId, pdf).catch(() => {});
      return pdf;
    }
  }, [locale]);

  const handleDownloadReport = useCallback(async (row: Row) => {
    if (!row.runId) return;
    try {
      const blob = await getReportBlob(row);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const safe = docLabel(row.doc, locale)
        .replace(/\.[a-z0-9]+$/i, '')
        .replace(/[^\p{L}\p{N}_\-]+/gu, '_')
        .replace(/^_+|_+$/g, '') || 'analysis';
      a.href = url;
      a.download = `${safe}_inclusify_report.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error(isHe
        ? 'לא ניתן להוריד דוח עבור ניתוח זה'
        : 'Could not download a report for this analysis');
    }
  }, [locale, isHe, getReportBlob]);

  // Ask a human to look at a stored analysis. Same contact pipeline the analyze
  // screen used in the original product — the report rides along as the email's
  // PDF attachment, so the reviewer gets the findings, not just a request.
  const handleRequestReview = useCallback(async (row: Row) => {
    if (!row.runId) return;
    setPreparingReview(row.runId);
    try {
      const blob = await getReportBlob(row);
      setReviewRow(row);
      setReviewBlob(blob);
    } catch {
      toast.error(isHe
        ? 'לא ניתן להכין את הדוח לבקשת סקירה'
        : 'Could not prepare the report for a review request');
    } finally {
      setPreparingReview(null);
    }
  }, [isHe, getReportBlob]);

  const loading = docsSwr.isLoading || historySwr.isLoading;

  if (loading) {
    return (
      <div className="flex-1 flex items-center justify-center py-20">
        <Loader2 className="w-8 h-8 animate-spin text-pride-purple" />
      </div>
    );
  }

  if (docsSwr.error) {
    return (
      <div className="flex-1 flex items-center justify-center py-20 text-center">
        <div>
          <p className="text-red-500 font-medium mb-3">{isHe ? 'לא ניתן לטעון את הרשימה. נסה שוב.' : 'Could not load your analyses. Please try again.'}</p>
          <button onClick={refresh} className="text-sm text-pride-purple hover:underline">{isHe ? 'נסה שוב' : 'Try again'}</button>
        </div>
      </div>
    );
  }

  const documents = docsSwr.data?.documents ?? [];
  const history = historySwr.data;
  const historyByDoc = new Map<string, HistoryEntry>();
  for (const a of history?.analyses ?? []) {
    // getHistory returns newest-first; keep the first (latest) run per document.
    if (!historyByDoc.has(a.document_id)) historyByDoc.set(a.document_id, a);
  }

  const rowStatus = (doc: MyDocument): RowStatus => {
    const s = doc.status;
    if (s === 'failed') return 'failed';
    if (s === 'running') return 'running';
    if (s === 'queued') return 'queued';
    if (s === 'cancelled') return 'cancelled';
    if (s === 'succeeded' || s === 'done') return 'completed';
    return historyByDoc.has(doc.document_id) ? 'completed' : 'queued';
  };

  const rows: Row[] = documents.map((doc) => {
    const status = rowStatus(doc);
    const entry = historyByDoc.get(doc.document_id);
    const runId = entry?.run_id ?? doc.reports.find((r) => r.run_id)?.run_id ?? null;
    const findingsCount = entry?.findings_count ?? doc.reports[0]?.findings_count ?? 0;
    return { doc, status, entry, runId, findingsCount, score: entry?.score ?? null };
  });

  const completed = rows.filter((r) => r.status === 'completed');
  const totalFindings = completed.reduce((s, r) => s + r.findingsCount, 0);
  const scored = completed.filter((r) => r.score != null);
  const avgScore = scored.length
    ? Math.floor(scored.reduce((s, r) => s + (r.score as number), 0) / scored.length)
    : null;
  const sev = completed.reduce(
    (acc, r) => {
      if (r.entry) {
        acc.high += r.entry.findings_high;
        acc.medium += r.entry.findings_medium;
        acc.low += r.entry.findings_low;
      }
      return acc;
    },
    { high: 0, medium: 0, low: 0 },
  );

  return (
    <>
      {activeRunId && <DetailModal runId={activeRunId} locale={locale} onClose={() => setActiveRunId(null)} />}

      <ConfirmDialog
        open={pendingDelete !== null}
        title={isHe ? 'למחוק את הניתוח?' : 'Delete this analysis?'}
        description={isHe
          ? 'הניתוח וכל הממצאים שלו יוסרו מההיסטוריה שלך. לא ניתן לבטל פעולה זו.'
          : 'The analysis and all of its findings will be removed from your history. This action cannot be undone.'}
        confirmLabel={isHe ? 'מחק' : 'Delete'}
        cancelLabel={isHe ? 'ביטול' : 'Cancel'}
        variant="danger"
        onConfirm={() => {
          if (pendingDelete?.runId) handleDelete(pendingDelete.runId);
          else if (pendingDelete) handleDeleteDoc(pendingDelete.doc.document_id);
          setPendingDelete(null);
        }}
        onCancel={() => setPendingDelete(null)}
      />

      <ConfirmDialog
        open={pendingCancel !== null}
        title={isHe ? 'לבטל את הניתוח?' : 'Cancel this analysis?'}
        description={isHe
          ? 'הניתוח יבוטל אך יישמר ל-24 שעות — תוכלו לחדש אותו בזמן הזה. לאחר מכן הוא יימחק לצמיתות.'
          : 'The analysis will be cancelled but kept for 24 hours — you can resume it during that time. After that it is permanently removed.'}
        confirmLabel={isHe ? 'בטל את הניתוח' : 'Cancel analysis'}
        cancelLabel={isHe ? 'המשך בניתוח' : 'Keep analyzing'}
        variant="danger"
        onConfirm={() => {
          if (pendingCancel) handleCancel(pendingCancel.doc.document_id);
          setPendingCancel(null);
        }}
        onCancel={() => setPendingCancel(null)}
      />

      {/* Same contact pipeline the analyze screen used in the original product,
          reached from a stored run instead of a live one. The report is passed
          already rendered so the reviewer receives exactly the PDF this row
          downloads. */}
      <ContactModal
        open={reviewRow !== null}
        onClose={() => { setReviewRow(null); setReviewBlob(null); }}
        locale={locale}
        reportBlob={reviewBlob}
        defaultSubject={reviewRow
          ? (isHe
              ? `בקשת סקירה נוספת: ${docLabel(reviewRow.doc, locale)}`
              : `Further review requested: ${docLabel(reviewRow.doc, locale)}`)
          : ''}
        defaultMessage={reviewRow
          ? (isHe
              ? `שלום,\n\nאשמח לסקירה נוספת של הניתוח המצורף עבור "${docLabel(reviewRow.doc, locale)}"${reviewRow.score != null ? ` (ציון ${reviewRow.score})` : ''}.\n\nתודה,`
              : `Hello,\n\nI'd appreciate a further review of the attached analysis for "${docLabel(reviewRow.doc, locale)}"${reviewRow.score != null ? ` (score ${reviewRow.score})` : ''}.\n\nThank you,`)
          : ''}
      />

      <div className="flex-1 w-full" style={{ maxWidth: 1200, margin: '0 auto', padding: '28px 16px 56px' }} dir={isHe ? 'rtl' : 'ltr'}>
        <h1 style={{ margin: 0, fontFamily: 'var(--font-heading)', fontWeight: 700, fontSize: 'var(--text-3xl)', color: 'var(--text-heading)' }}>
          {isHe ? 'הניתוחים שלי' : 'My Analyses'}
        </h1>
        <p style={{ margin: '4px 0 24px', fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}>
          {isHe ? 'כל מסמך שהעליתם, עם הסטטוס, הציון והממצאים שלו' : "Every document you've uploaded, with its status, score, and findings"}
        </p>

        {/* KPI row */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12, marginBottom: 20 }}>
          <Kpi icon={<FileText size={17} />} label={isHe ? 'סה״כ מסמכים' : 'Total Documents'} value={rows.length} tint="var(--brand-soft)" fg="var(--brand)" />
          <Kpi icon={<TrendingUp size={17} />} label={isHe ? 'ציון ממוצע' : 'Avg. Score'} value={avgScore != null ? `${avgScore}%` : '—'} tint="rgb(59 130 246 / 0.12)" fg="#2563eb" />
          <Kpi icon={<AlertTriangle size={17} />} label={isHe ? 'סה״כ ממצאים' : 'Total Findings'} value={totalFindings} tint="var(--status-warning-bg)" fg="var(--status-warning)" />
        </div>

        {/* Findings by severity */}
        {totalFindings > 0 && (
          <div style={{ borderRadius: 'var(--radius-xl)', border: '1px solid var(--border-subtle)', background: 'var(--surface-card)', padding: 16, marginBottom: 20 }}>
            <p style={{ margin: '0 0 10px', fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--text-body)' }}>
              {isHe ? 'ממצאים לפי חומרה' : 'Findings by severity'}
            </p>
            <div style={{ display: 'flex', gap: 3, height: 10, borderRadius: 999, overflow: 'hidden', marginBottom: 10 }}>
              {sev.high > 0 && <div style={{ background: '#ef4444', width: `${(sev.high / totalFindings) * 100}%` }} />}
              {sev.medium > 0 && <div style={{ background: '#f59e0b', width: `${(sev.medium / totalFindings) * 100}%` }} />}
              {sev.low > 0 && <div style={{ background: '#3b82f6', width: `${(sev.low / totalFindings) * 100}%` }} />}
            </div>
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 'var(--text-xs)', color: 'var(--text-body)' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 8, height: 8, borderRadius: 999, background: '#ef4444' }} />{isHe ? 'גבוה' : 'High'}: {sev.high}</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 8, height: 8, borderRadius: 999, background: '#f59e0b' }} />{isHe ? 'בינוני' : 'Medium'}: {sev.medium}</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 8, height: 8, borderRadius: 999, background: '#3b82f6' }} />{isHe ? 'נמוך' : 'Low'}: {sev.low}</span>
            </div>
          </div>
        )}

        {/* List */}
        {rows.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 text-center">
            <div className="p-5 bg-slate-100 dark:bg-slate-800 rounded-full mb-5">
              <History className="w-10 h-10 text-slate-400" />
            </div>
            <h2 className="text-xl font-bold text-slate-800 dark:text-slate-100 mb-2">{isHe ? 'עדיין אין ניתוחים' : 'No analyses yet'}</h2>
            <p className="text-slate-500 dark:text-slate-400 text-sm max-w-xs">
              {isHe ? 'לאחר שתעלו מסמך לניתוח, הוא יופיע כאן עם הסטטוס והתוצאות שלו.' : 'Once you upload a document, it will appear here with its status and results.'}
            </p>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {rows.map((r) => {
              const completedRow = r.status === 'completed';
              const openReport = completedRow && r.runId ? () => setActiveRunId(r.runId!) : undefined;
              return (
                <div
                  key={r.doc.document_id}
                  onClick={openReport}
                  role={openReport ? 'button' : undefined}
                  tabIndex={openReport ? 0 : undefined}
                  onKeyDown={openReport ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openReport(); } } : undefined}
                  style={{
                    cursor: openReport ? 'pointer' : 'default', borderRadius: 'var(--radius-xl)',
                    border: '1px solid var(--border-subtle)', background: 'var(--surface-card)',
                    padding: 16, display: 'flex', gap: 14, alignItems: 'flex-start',
                  }}
                >
                  {completedRow ? <ScoreRing score={r.score} /> : <StatusGlyph status={r.status} />}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8 }}>
                      <p style={{ margin: 0, fontWeight: 600, color: 'var(--text-heading)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={docLabel(r.doc, locale)}>
                        {docLabel(r.doc, locale)}
                      </p>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 'none' }} onClick={(e) => e.stopPropagation()}>
                        {(r.status === 'failed' || r.status === 'cancelled') && config.queue && (
                          <button onClick={() => handleReanalyze(r.doc.document_id)}
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--brand)', background: 'var(--brand-soft)', border: 'none', borderRadius: 999, padding: '4px 10px', cursor: 'pointer' }}>
                            <RotateCcw size={12} /> {r.status === 'cancelled' ? (isHe ? 'חדש ניתוח' : 'Resume') : (isHe ? 'נתח מחדש' : 'Re-analyze')}
                          </button>
                        )}
                        {(r.status === 'queued' || r.status === 'running') && config.queue && (
                          <button onClick={() => setPendingCancel(r)}
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 'var(--text-xs)', fontWeight: 500, color: 'var(--text-faint)', background: 'none', border: '1px solid var(--border-subtle)', borderRadius: 999, padding: '4px 10px', cursor: 'pointer' }}>
                            <X size={12} /> {isHe ? 'בטל' : 'Cancel'}
                          </button>
                        )}
                        {completedRow && r.runId && (
                          <button onClick={() => handleDownloadReport(r)} title={isHe ? 'הורדת דוח' : 'Download report'} aria-label={isHe ? 'הורדת דוח' : 'Download report'}
                            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-faint)', display: 'flex' }}>
                            <Download size={15} />
                          </button>
                        )}
                        {completedRow && r.runId && (
                          <button onClick={() => handleRequestReview(r)}
                            disabled={preparingReview === r.runId}
                            title={isHe ? 'בקשת סקירה נוספת' : 'Request further review'}
                            aria-label={isHe ? 'בקשת סקירה נוספת' : 'Request further review'}
                            style={{ background: 'none', border: 'none', cursor: preparingReview === r.runId ? 'wait' : 'pointer', color: 'var(--text-faint)', display: 'flex' }}>
                            {preparingReview === r.runId
                              ? <Loader2 size={15} className="animate-spin" />
                              : <MessageSquarePlus size={15} />}
                          </button>
                        )}
                        {((completedRow && r.runId) || r.status === 'cancelled' || r.status === 'failed') && (
                          <button onClick={() => setPendingDelete(r)} title={isHe ? 'מחק' : 'Delete'} aria-label={isHe ? 'מחק' : 'Delete'}
                            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-faint)', display: 'flex' }}>
                            <Trash2 size={15} />
                          </button>
                        )}
                      </div>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6, marginTop: 4 }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-faint)' }}>{formatDate(r.doc.created_at, locale)}</span>
                      {r.doc.page_count != null && r.doc.page_count > 0 && (
                        <>
                          <Dot />
                          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-faint)' }}>{r.doc.page_count} {isHe ? 'עמ׳' : 'pp.'}</span>
                        </>
                      )}
                      {r.doc.language && (
                        <>
                          <Dot />
                          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-faint)', textTransform: 'uppercase' }}>{r.doc.language}</span>
                        </>
                      )}
                      <Dot />
                      <StatusPill status={r.status} locale={locale} />
                    </div>
                    {r.status === 'failed' && r.doc.error && (
                      <p style={{ margin: '6px 0 0', fontSize: 'var(--text-xs)', color: 'var(--status-danger)' }}>
                        {r.doc.error}
                      </p>
                    )}
                    {completedRow && (
                      r.findingsCount > 0 && r.entry ? (
                        <div style={{ display: 'flex', gap: 12, marginTop: 8, flexWrap: 'wrap' }}>
                          {r.entry.findings_high > 0 && <SevChip color="#ef4444" count={r.entry.findings_high} label={isHe ? 'גבוה' : 'High'} />}
                          {r.entry.findings_medium > 0 && <SevChip color="#f59e0b" count={r.entry.findings_medium} label={isHe ? 'בינוני' : 'Medium'} />}
                          {r.entry.findings_low > 0 && <SevChip color="#3b82f6" count={r.entry.findings_low} label={isHe ? 'נמוך' : 'Low'} />}
                        </div>
                      ) : (
                        <p style={{ margin: '6px 0 0', fontSize: 'var(--text-xs)', color: 'var(--status-success)', fontWeight: 600 }}>{isHe ? 'לא נמצאו בעיות' : 'No issues found'}</p>
                      )
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </>
  );
}

function SevChip({ color, count, label }: { color: string; count: number; label: string }) {
  return (
    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-body)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      <span style={{ width: 8, height: 8, borderRadius: 999, background: color }} />{count} {label}
    </span>
  );
}

function Dot() {
  return <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-faint)' }}>·</span>;
}
