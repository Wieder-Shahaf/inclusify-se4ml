'use client';

import { useParams } from 'next/navigation';
import useSWR from 'swr';
import {
  getMyDocuments,
  type MyDocument,
  type DocumentReport,
  type MyDocumentsResponse,
} from '@/lib/api/client';
import { useConfig } from '@/hooks/useConfig';
import { useMyForumStats } from '@/lib/api/forum';
import { FileText, Clock, FolderOpen, Loader2, MessageSquare, ThumbsDown, ThumbsUp } from 'lucide-react';

// ── helpers ────────────────────────────────────────────────────────────────

// Live-poll only while at least one document is still queued/running (T-B1.2).
// No WebSocket here by design — the push notification is T-B1.3.
const POLL_MS = 3000;
const NON_TERMINAL = new Set(['queued', 'running']);

function hasActiveJob(data: MyDocumentsResponse | undefined): boolean {
  return (data?.documents ?? []).some((d) => d.status != null && NON_TERMINAL.has(d.status));
}

function formatDate(iso: string | null, locale: string): string {
  if (!iso) return locale === 'he' ? 'לא ידוע' : 'Unknown';
  return new Date(iso).toLocaleDateString(locale === 'he' ? 'he-IL' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric',
  });
}

function docLabel(doc: MyDocument, locale: string): string {
  return doc.title || doc.filename || (locale === 'he' ? 'טקסט ללא שם' : 'Untitled text');
}

// Generic status seam (T-B1.2 will re-source `status` from analysis_jobs —
// any value not in this map still renders, just without a friendly label.
const STATUS_META: Record<string, { en: string; he: string; className: string }> = {
  queued: { en: 'Queued', he: 'בתור', className: 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300' },
  running: { en: 'Running', he: 'בעיבוד', className: 'bg-blue-100 text-blue-700 dark:bg-blue-950/30 dark:text-blue-300' },
  succeeded: { en: 'Completed', he: 'הושלם', className: 'bg-green-100 text-green-700 dark:bg-green-950/30 dark:text-green-300' },
  done: { en: 'Completed', he: 'הושלם', className: 'bg-green-100 text-green-700 dark:bg-green-950/30 dark:text-green-300' },
  failed: { en: 'Failed', he: 'נכשל', className: 'bg-red-100 text-red-700 dark:bg-red-950/30 dark:text-red-300' },
};

function StatusBadge({ status, locale }: { status: string | null; locale: string }) {
  const isHe = locale === 'he';
  if (!status) {
    return (
      <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
        {isHe ? 'אין ניתוח עדיין' : 'No analysis yet'}
      </span>
    );
  }
  const meta = STATUS_META[status];
  const label = meta ? (isHe ? meta.he : meta.en) : status;
  const className = meta?.className ?? 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300';
  return <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${className}`}>{label}</span>;
}

// ── Report row (the queue's per-report status, T-B1.2 seam) ────────────────

function ReportRow({ report, locale }: { report: DocumentReport; locale: string }) {
  const isHe = locale === 'he';
  return (
    <div className="flex items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400 py-1.5 border-t border-slate-100 dark:border-slate-800 first:border-t-0">
      <span className="flex items-center gap-1">
        <Clock className="w-3 h-3" />{formatDate(report.started_at, locale)}
      </span>
      <span>{report.findings_count} {isHe ? 'ממצאים' : 'findings'}</span>
      <StatusBadge status={report.status} locale={locale} />
    </div>
  );
}

// ── Document row ─────────────────────────────────────────────────────────────

function DocumentRow({ doc, locale }: { doc: MyDocument; locale: string }) {
  const isHe = locale === 'he';
  const label = docLabel(doc, locale);

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <div className="p-2.5 rounded-lg bg-slate-100 dark:bg-slate-800 shrink-0">
            <FileText className="w-5 h-5 text-pride-purple" />
          </div>
          <div className="min-w-0">
            <p className="font-semibold text-slate-900 dark:text-slate-100 truncate" title={label}>
              {label}
            </p>
            <div className="flex flex-wrap items-center gap-2 mt-1">
              <span className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-1">
                <Clock className="w-3 h-3" />{formatDate(doc.created_at, locale)}
              </span>
              {doc.page_count != null && doc.page_count > 0 && (
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  {doc.page_count} {isHe ? 'עמ׳' : 'pp.'}
                </span>
              )}
              {doc.language && (
                <span className="text-xs text-slate-500 dark:text-slate-400 uppercase">{doc.language}</span>
              )}
            </div>
          </div>
        </div>
        <StatusBadge status={doc.status} locale={locale} />
      </div>

      {doc.reports.length > 0 && (
        <div className="mt-3">
          {doc.reports.map((r) => (
            <ReportRow key={r.run_id} report={r} locale={locale} />
          ))}
        </div>
      )}
    </div>
  );
}

// ── Empty state ────────────────────────────────────────────────────────────

function EmptyState({ locale }: { locale: string }) {
  const isHe = locale === 'he';
  return (
    <div className="flex flex-col items-center justify-center py-20 text-center">
      <div className="p-5 bg-slate-100 dark:bg-slate-800 rounded-full mb-5">
        <FolderOpen className="w-10 h-10 text-slate-400" />
      </div>
      <h2 className="text-xl font-bold text-slate-800 dark:text-slate-100 mb-2">
        {isHe ? 'עדיין אין מסמכים' : 'No documents yet'}
      </h2>
      <p className="text-slate-500 dark:text-slate-400 text-sm max-w-xs">
        {isHe
          ? 'לאחר שתעלו מסמך לניתוח, הוא יופיע כאן עם הדוחות והסטטוס שלו.'
          : 'Once you upload a document for analysis, it will appear here with its reports and status.'}
      </p>
    </div>
  );
}

// ── Forum stats card (T-C1.3) — gated on the forum feature flag ────────────

function ForumStatsCard({ locale }: { locale: string }) {
  const isHe = locale === 'he';
  const { stats } = useMyForumStats();
  if (!stats) return null;

  const items = [
    { icon: FileText, label: isHe ? 'פוסטים' : 'Posts', value: stats.posts },
    { icon: MessageSquare, label: isHe ? 'תגובות' : 'Comments', value: stats.comments },
    { icon: ThumbsUp, label: isHe ? 'לייקים שהתקבלו' : 'Likes received', value: stats.likes_received },
    { icon: ThumbsDown, label: isHe ? 'דיסלייקים שהתקבלו' : 'Dislikes received', value: stats.dislikes_received },
  ];

  return (
    <div className="mb-6 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5">
      <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-300 mb-3">
        {isHe ? 'הפעילות שלי בפורום' : 'My forum activity'}
      </h2>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {items.map(({ icon: Icon, label, value }) => (
          <div key={label} className="rounded-lg bg-slate-50 dark:bg-slate-800 p-3 text-center">
            <Icon className="w-4 h-4 mx-auto text-pride-purple" />
            <p className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">{value}</p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">{label}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const params = useParams();
  const locale = (params?.locale as string) ?? 'en';
  const isHe = locale === 'he';
  const config = useConfig();

  const { data, error, isLoading } = useSWR('my-documents', () => getMyDocuments(), {
    revalidateOnFocus: false,
    refreshInterval: (latestData) => (hasActiveJob(latestData) ? POLL_MS : 0),
  });

  if (isLoading) {
    return (
      <div className="flex-1 flex items-center justify-center py-20">
        <Loader2 className="w-8 h-8 animate-spin text-pride-purple" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex-1 flex items-center justify-center py-20 text-center">
        <p className="text-red-500 font-medium">
          {isHe ? 'לא ניתן לטעון את המסמכים. נסה שוב.' : 'Could not load documents. Please try again.'}
        </p>
      </div>
    );
  }

  const documents = data?.documents ?? [];

  return (
    <div className="flex-1 max-w-4xl mx-auto w-full px-4 py-8" dir={isHe ? 'rtl' : 'ltr'}>
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-slate-900 dark:text-slate-100">
          {isHe ? 'המסמכים שלי' : 'My Documents'}
        </h1>
        <p className="mt-1 text-slate-500 dark:text-slate-400 text-sm">
          {isHe
            ? 'כל המסמכים שהעליתם, עם הדוחות והסטטוס של כל אחד מהם'
            : 'All the documents you have uploaded, with their reports and status'}
        </p>
      </div>

      {config.forum && <ForumStatsCard locale={locale} />}

      {documents.length === 0 ? (
        <EmptyState locale={locale} />
      ) : (
        <div className="space-y-3">
          {documents.map((doc) => (
            <DocumentRow key={doc.document_id} doc={doc} locale={locale} />
          ))}
        </div>
      )}
    </div>
  );
}
