'use client';

import { useState, useCallback, useEffect, useRef } from 'react';
import { useTranslations, useLocale } from 'next-intl';
import { motion, AnimatePresence } from 'framer-motion';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import AnnotationSidePanel from '@/components/AnnotationSidePanel';
import ProcessingAnimation from '@/components/ProcessingAnimation';
import HealthWarningBanner from '@/components/HealthWarningBanner';
import { Annotation } from '@/components/AnnotatedText';
import {
  analyzeText, uploadFile, uploadBatch, healthCheck, modelHealthCheck,
  uploadReportPdf, AnalysisCancelledError, AnalysisResult,
} from '@/lib/api/client';
import ConfirmDialog from '@/components/ConfirmDialog';
import { exportReport, dataUriToPdfBlob } from '@/lib/exportReport';
import { computeCleanScore } from '@/lib/score';
import { registerNavigationGuard } from '@/lib/navigationGuard';
import { useAuth } from '@/contexts/AuthContext';
import { useLiveAnnouncer } from '@/contexts/LiveAnnouncerContext';
import { useConfig } from '@/hooks/useConfig';
import { createPost, ForumApiError } from '@/lib/api/forum';
import AnalysisReport from '@/components/analyze/AnalysisReport';
import MultiProcessing from '@/components/analyze/MultiProcessing';
import { refreshMyAnalyses } from '@/lib/myAnalyses';
import { Button, SegmentedControl, Switch, Textarea, Tooltip } from '@/components/ids';
import {
  FileText, Type, Lock, UploadCloud, ScanSearch, Sparkles,
  BarChart3, ShieldCheck, X,
} from 'lucide-react';

type Severity = 'outdated' | 'biased' | 'potentially_offensive' | 'factually_incorrect';
type ViewState = 'upload' | 'processing' | 'multi-processing' | 'results';

interface AnalysisData {
  text: string;
  /** Merged flagged-char count / total chars behind summary.score (when known). */
  flaggedChars?: number | null;
  totalChars?: number | null;
  annotations: Annotation[];
  results: Array<{
    phrase: string;
    severity: Severity;
    category?: string;
    explanation: string;
    suggestion?: string;
    references?: Array<{ label: string; url: string }>;
  }>;
  counts: Record<Severity, number>;
  summary: {
    totalIssues: number;
    score: number;
    recommendations: string[];
  };
}

const emptyAnalysis: AnalysisData = {
  text: '',
  annotations: [],
  results: [],
  counts: { outdated: 0, biased: 0, potentially_offensive: 0, factually_incorrect: 0 },
  summary: { totalIssues: 0, score: 100, recommendations: [] },
};

const MAX_FILES = 10;
const MAX_FILE_MB = 50;
const MAX_TOTAL_MB = 500;
const ACCEPT = '.pdf,.docx,.pptx,.txt';
const VALID_EXT = ['pdf', 'docx', 'pptx', 'txt'];

// Human-readable size: small documents rounded to "0.0MB" read as broken.
function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))}KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`;
}

function fileTypeMeta(name: string): { label: string; bg: string } {
  const ext = (name.split('.').pop() || '').toLowerCase();
  if (ext === 'pdf') return { label: 'PDF', bg: '#e11d48' };
  if (ext === 'docx' || ext === 'doc') return { label: 'DOC', bg: '#2563eb' };
  if (ext === 'pptx' || ext === 'ppt') return { label: 'PPT', bg: '#ea580c' };
  return { label: 'TXT', bg: '#64748b' };
}

export default function AnalyzePage() {
  const t = useTranslations('analyzer');
  const locale = useLocale();
  const isHebrew = locale === 'he';
  const { user } = useAuth();
  const loggedIn = !!user;
  const { forum, queue } = useConfig();
  const canMulti = loggedIn && queue;
  const { announce } = useLiveAnnouncer();

  const router = useRouter();
  const [viewState, setViewState] = useState<ViewState>('upload');
  const [fileName, setFileName] = useState('');
  const [inputMode, setInputMode] = useState<'upload' | 'paste'>('upload');
  const [pastedText, setPastedText] = useState('');
  // Navigation guard: where the user tried to go while analysis was running —
  // either an intercepted link (href) or a programmatic navigation (proceed).
  const [pendingNav, setPendingNav] = useState<{ href?: string; proceed?: () => void } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const cancelledRef = useRef(false);
  // Run ID whose report PDF was already uploaded to storage (dedupe guard)
  const reportUploadedForRun = useRef<string | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisData>(emptyAnalysis);
  const [selectedAnnotation, setSelectedAnnotation] = useState<Annotation | null>(null);
  const [selectedResultIndex, setSelectedResultIndex] = useState<number | null>(null);
  const [sidePanelOpen, setSidePanelOpen] = useState(false);
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [modelAvailable, setModelAvailable] = useState<boolean | null>(null);
  const [currentRunId, setCurrentRunId] = useState<string | undefined>();
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [processingStage, setProcessingStage] = useState<'uploading' | 'parsing' | 'analyzing' | 'generating' | 'complete'>('uploading');
  const [privateMode, setPrivateMode] = useState(false);
  // Multi-file intake (Epic B queue)
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  // Share to forum
  const [confirmShareOpen, setConfirmShareOpen] = useState(false);
  const [sharing, setSharing] = useState(false);

  useEffect(() => {
    const checkHealth = async () => {
      const healthy = await healthCheck();
      setBackendHealthy(healthy);
      if (healthy) {
        const model = await modelHealthCheck();
        setModelAvailable(model.available);
      } else {
        setModelAvailable(false);
      }
    };
    checkHealth();
    const interval = setInterval(checkHealth, 30000);
    return () => clearInterval(interval);
  }, []);

  // Split out of handleApiError so the batch path can put the SAME specific
  // message in a toast: once the user has followed "Go to My Analyses" this
  // component is unmounted, and the inline banner handleApiError sets can no
  // longer reach them.
  const apiErrorMessage = useCallback((error: unknown) => {
    if (!(error instanceof Error)) return t('errors.generic');
    const errorText = error.message.toLowerCase();
    if (errorText.includes('analysis_unavailable') || errorText.includes('503')) {
      return t('errors.serviceUnavailable');
    } else if (errorText.includes('password-protected') || errorText.includes('password')) {
      return t('errors.passwordProtected');
    } else if (errorText.includes('scanned') || errorText.includes('no extractable text')) {
      return t('errors.scannedPdf');
    } else if (errorText.includes('corrupted')) {
      return t('errors.corruptedFile');
    } else if (errorText.includes('50 pages') || errorText.includes('page limit')) {
      return t('errors.tooManyPages');
    } else if (errorText.includes('50mb') || errorText.includes('file size')) {
      return t('errors.fileTooLarge');
    } else if (errorText.includes('upload')) {
      return t('errors.uploadFailed');
    }
    return t('errors.generic');
  }, [t]);

  const handleApiError = useCallback((error: unknown) => {
    const message = apiErrorMessage(error);
    setErrorMessage(message);
    setViewState('upload');
    announce(message, 'assertive');
  }, [apiErrorMessage, announce]);

  // Shared post-analysis step: adopt the backend's stored clean-text score
  // (client mirror only as fallback, e.g. demo mode) and switch to results
  const finishAnalysis = useCallback((text: string, result: AnalysisResult) => {
    const score = result.score ?? computeCleanScore(result.annotations, text.length);

    const recommendations: string[] = [];
    if (result.counts.potentially_offensive > 0) recommendations.push(t('recommendations.potentially_offensive'));
    if (result.counts.factually_incorrect > 0) recommendations.push(t('recommendations.factually_incorrect'));
    if (result.counts.biased > 0) recommendations.push(t('recommendations.biased'));
    if (result.counts.outdated > 0) recommendations.push(t('recommendations.outdated'));
    if (recommendations.length === 0) recommendations.push(t('recommendations.excellent'));

    setAnalysis({
      text,
      flaggedChars: result.flaggedChars ?? null,
      totalChars: result.totalChars ?? text.length,
      annotations: result.annotations,
      results: result.results,
      counts: result.counts,
      summary: {
        totalIssues: Object.values(result.counts).reduce((a, b) => a + b, 0),
        score,
        recommendations,
      },
    });
    setCurrentRunId(result.runId);
    setSelectedResultIndex(null);
    setViewState('results');
    announce(t('a11y.analysisComplete', { count: Object.values(result.counts).reduce((a, b) => a + b, 0) }));
  }, [t, announce]);

  const handleFileSelect = useCallback(async (file: File) => {
    setErrorMessage(null);
    setFileName(file.name);
    setViewState('processing');
    announce(t('a11y.uploadStarted'));

    cancelledRef.current = false;
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      setProcessingStage('uploading');
      const uploadResult = await uploadFile(file, controller.signal, privateMode);
      setProcessingStage('analyzing');

      const result = await analyzeText(uploadResult.text, {
        language: 'auto',
        privateMode,
        useAuth: true,
        signal: controller.signal,
        fileMeta: {
          filename: uploadResult.filename,
          mimeType: uploadResult.mimeType,
          inputType: uploadResult.inputType,
          pageCount: uploadResult.pageCount,
          title: uploadResult.title,
          author: uploadResult.author,
          detectedLanguage: uploadResult.detectedLanguage,
          fileStorageRef: uploadResult.fileStorageRef,
          chunks: uploadResult.chunks,
        },
      });

      setProcessingStage('complete');
      finishAnalysis(uploadResult.text, result);
    } catch (error) {
      if (error instanceof AnalysisCancelledError || cancelledRef.current) return;
      console.error('Analysis failed:', error);
      handleApiError(error);
    }
  }, [t, handleApiError, privateMode, announce, finishAnalysis]);

  // Direct text input: feeds the same analysis pipeline but skips upload/extraction.
  const handleAnalyzeRawText = useCallback(async () => {
    const text = pastedText.trim();
    if (text.length < 20) {
      setErrorMessage(t('textTooShort'));
      return;
    }
    setErrorMessage(null);
    setFileName(t('pastedTextName'));
    setViewState('processing');
    setProcessingStage('analyzing');
    announce(t('a11y.uploadStarted'));

    cancelledRef.current = false;
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const result = await analyzeText(text, {
        language: 'auto',
        privateMode,
        useAuth: true,
        signal: controller.signal,
      });

      setProcessingStage('complete');
      finishAnalysis(text, result);
    } catch (error) {
      if (error instanceof AnalysisCancelledError || cancelledRef.current) return;
      console.error('Analysis failed:', error);
      handleApiError(error);
    }
  }, [pastedText, t, handleApiError, privateMode, announce, finishAnalysis]);

  // Multi-document intake: enqueue all files on the batch endpoint (Epic B).
  // Switch to the confirmation view IMMEDIATELY — extraction of many files is
  // synchronous and slow, so we don't make the user stare at a spinner waiting
  // for it. The upload runs in the background; per-file failures come back as
  // `skipped` (the batch no longer aborts on one bad file), and a total failure
  // reverts to the upload view with an error.
  const handleBatchUpload = useCallback(async () => {
    setErrorMessage(null);
    // The confirmation screen (with its "Go to My Analyses" link) renders NOW,
    // while the upload is still in flight — that is deliberate, the point of
    // the queue is that the user can leave. It does mean they can land on My
    // Analyses before these documents exist, which the refresh below repairs.
    // Everything after the await must therefore assume this component is
    // already unmounted: setState is a no-op, only global effects land.
    setViewState('multi-processing');
    try {
      const res = await uploadBatch(files);
      if (res?.skipped?.length) {
        toast.warning(
          `${res.skipped.length} file(s) couldn't be processed and were skipped: ` +
          res.skipped.map((s) => s.filename).join(', '),
        );
      }
      // The rows exist as of now. Revalidate the two keys My Analyses reads
      // (same keys UserChannelListener refreshes on report_ready) so the page
      // fills in whether the user is already sitting on it having arrived
      // early, or has not left this screen yet and will arrive to a warm cache.
      refreshMyAnalyses();
    } catch (error) {
      if (error instanceof AnalysisCancelledError) return;
      console.error('Batch upload failed:', error);
      // handleApiError only sets page state, which reaches nobody once the user
      // has followed the link — without a toast they would sit on an empty My
      // Analyses with no idea the upload never landed.
      toast.error(apiErrorMessage(error));
      handleApiError(error);
    }
  }, [files, handleApiError, apiErrorMessage]);

  // Warn before leaving while an analysis is running, and intercept in-app
  // link navigation so we can cancel the job gracefully before leaving.
  useEffect(() => {
    if (viewState !== 'processing') return;

    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    const handleClickCapture = (e: MouseEvent) => {
      const anchor = (e.target as HTMLElement).closest?.('a[href]') as HTMLAnchorElement | null;
      if (!anchor) return;
      const href = anchor.getAttribute('href');
      if (!href || href.startsWith('#')) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || anchor.target === '_blank') return;
      e.preventDefault();
      e.stopPropagation();
      setPendingNav({ href });
    };

    window.addEventListener('beforeunload', handleBeforeUnload);
    document.addEventListener('click', handleClickCapture, true);
    const unregister = registerNavigationGuard((proceed) => setPendingNav({ proceed }));
    return () => {
      window.removeEventListener('beforeunload', handleBeforeUnload);
      document.removeEventListener('click', handleClickCapture, true);
      unregister();
    };
  }, [viewState]);

  const handleReset = useCallback(() => {
    setViewState('upload');
    setFileName('');
    setPastedText('');
    setAnalysis(emptyAnalysis);
    setSelectedAnnotation(null);
    setSelectedResultIndex(null);
    setSidePanelOpen(false);
    setErrorMessage(null);
    setProcessingStage('uploading');
    setPrivateMode(false);
    setFiles([]);
    setFileError('');
  }, []);

  // User confirmed leaving mid-analysis: abort the in-flight request and navigate.
  const confirmLeave = useCallback(() => {
    const target = pendingNav;
    cancelledRef.current = true;
    abortRef.current?.abort();
    setPendingNav(null);
    handleReset();
    if (target?.href) router.push(target.href);
    else target?.proceed?.();
  }, [pendingNav, handleReset, router]);

  // ── Derived results (confidence floor ≥ 0.30) ──────────────────────────────
  const wordCount = analysis.text.split(/\s+/).filter(Boolean).length;

  const getResultConfidence = (result: AnalysisData['results'][0]) =>
    (analysis.annotations.find(
      (a) => a.label.toLowerCase() === result.phrase.toLowerCase(),
    ) ??
    analysis.annotations.find(
      (a) =>
        a.label.toLowerCase().includes(result.phrase.toLowerCase()) ||
        result.phrase.toLowerCase().includes(a.label.toLowerCase()),
    ))?.confidence;

  // Hide only findings the provider itself was unsure about; never hide a
  // confident finding (mock's fixed 1.0 or a strong vLLM call). A prior bug
  // discarded every high-confidence finding — do NOT reintroduce an upper bound.
  const confidenceFiltered = analysis.results.filter(r => {
    const conf = getResultConfidence(r);
    if (conf == null) return true;
    return conf >= 0.30;
  });

  const filteredCounts: Record<Severity, number> = {
    outdated: 0, biased: 0, potentially_offensive: 0, factually_incorrect: 0,
  };
  for (const r of confidenceFiltered) filteredCounts[r.severity]++;

  const totalIssues =
    filteredCounts.outdated +
    filteredCounts.biased +
    filteredCounts.potentially_offensive +
    filteredCounts.factually_incorrect;

  const severityOrder: Record<Severity, number> = {
    factually_incorrect: 0,
    potentially_offensive: 1,
    biased: 2,
    outdated: 3,
  };
  const filteredResults = [...confidenceFiltered].sort(
    (a, b) => severityOrder[a.severity] - severityOrder[b.severity],
  );

  // Only phrases that passed confidence filtering are exported/highlighted.
  const visiblePhrases = new Set(confidenceFiltered.map(r => r.phrase.toLowerCase()));
  const visibleAnnotations = analysis.annotations.filter(ann =>
    visiblePhrases.has(ann.label.toLowerCase()),
  );

  // The score is fixed at analysis time (backend-stored, clean-text %) — the
  // same value shown here, in the exported report, and in My Analyses.
  const score = analysis.summary.score;

  // Persist the generated report PDF for signed-in, non-private runs so it can
  // be re-downloaded later from My Analyses. Best-effort: failures are silent —
  // the user can always export locally from this view.
  useEffect(() => {
    if (viewState !== 'results' || !user || privateMode || !currentRunId) return;
    if (reportUploadedForRun.current === currentRunId) return;
    reportUploadedForRun.current = currentRunId;
    (async () => {
      try {
        const dataUri = await exportReport(analysis, {
          fileName,
          locale,
          returnBase64: true,
          filteredResults,
          visibleAnnotations,
          displayScore: score,
          displayCounts: filteredCounts,
          recommendations: analysis.summary.recommendations,
        });
        const pdf = dataUriToPdfBlob(dataUri);
        if (pdf) await uploadReportPdf(currentRunId, pdf);
      } catch {
        // best-effort — report storage must never disturb the results view
      }
    })();
    // filteredResults/visibleAnnotations/filteredCounts/score all derive from
    // `analysis`, so it stands in for them in the dependency list.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewState, currentRunId, user, privateMode, analysis, fileName, locale]);

  const handleExport = () => {
    exportReport(analysis, {
      fileName,
      locale,
      filteredResults,
      visibleAnnotations,
      displayScore: score,
      displayCounts: filteredCounts,
      recommendations: analysis.summary.recommendations,
    });
  };

  // Feedback path (preserved): a finding card opens the side panel with its
  // matching annotation, carrying run_id + private_mode for feedback submission.
  const handleFindingClick = useCallback((result: AnalysisData['results'][0], index: number) => {
    setSelectedResultIndex(index);
    const annotation =
      analysis.annotations.find(
        (a) => a.label.toLowerCase() === result.phrase.toLowerCase(),
      ) ??
      analysis.annotations.find(
        (a) =>
          a.label.toLowerCase().includes(result.phrase.toLowerCase()) ||
          result.phrase.toLowerCase().includes(a.label.toLowerCase()),
      );
    if (!annotation) return;
    setSelectedAnnotation(annotation);
    setSidePanelOpen(true);
  }, [analysis.annotations]);

  // Share to Forum: generate the same PDF report as Download, then post it via
  // the existing forum client (multipart title/body/file). Reuses exportReport.
  const handleShareToForum = async () => {
    setConfirmShareOpen(false);
    setSharing(true);
    try {
      const dataUri = await exportReport(analysis, {
        fileName,
        locale,
        filteredResults,
        visibleAnnotations,
        displayScore: score,
        displayCounts: filteredCounts,
        recommendations: analysis.summary.recommendations,
        returnBase64: true,
      });
      if (typeof dataUri !== 'string') throw new Error('Report generation failed');
      const blob = await (await fetch(dataUri)).blob();
      const safeName = (fileName || 'analysis').replace(/\.[a-z0-9]+$/i, '') + '_inclusify_report.pdf';
      const file = new File([blob], safeName, { type: 'application/pdf' });
      const title = `Analysis of ${fileName} — ${score}% clean`;
      const body = `Sharing my Inclusify analysis of "${fileName}". Clean-text score: ${score}% with ${totalIssues} finding(s). The full report is attached.`;
      const post = await createPost(title, body, file);
      toast.success('Shared to the forum.');
      router.push(`/${locale}/forum/${post.post_id}`);
    } catch (err) {
      if (err instanceof ForumApiError) {
        toast.error(err.code === 'moderation_blocked' ? `Blocked by moderation: ${err.message}` : err.message);
      } else {
        console.error('Share to forum failed:', err);
        toast.error('Could not share to the forum. Please try again.');
      }
    } finally {
      setSharing(false);
    }
  };

  // ── File selection helpers (multi-file dropzone) ───────────────────────────
  const addFiles = useCallback((list: FileList | File[]) => {
    const picked = Array.from(list);
    if (!picked.length) return;
    const valid = picked.filter(f => VALID_EXT.includes((f.name.split('.').pop() || '').toLowerCase()));
    if (!valid.length) { setFileError(t('fileError')); return; }
    if (!canMulti) {
      setFiles(valid.slice(0, 1));
      setFileError('');
      return;
    }
    setFiles(prev => {
      const room = MAX_FILES - prev.length;
      if (room <= 0) {
        setFileError(`You can upload up to ${MAX_FILES} files at once.`);
        return prev;
      }
      const accepted = valid.slice(0, room);
      const skipped = valid.length - accepted.length;
      setFileError(skipped > 0 ? `Up to ${MAX_FILES} files at once — ${skipped} skipped.` : '');
      return [...prev, ...accepted];
    });
  }, [canMulti, t]);

  const removeFile = (i: number) => {
    setFiles(fs => fs.filter((_, idx) => idx !== i));
    setFileError('');
  };
  const isOversized = (f: File) => f.size > MAX_FILE_MB * 1024 * 1024;
  const hasOversized = files.some(isOversized);
  const totalMb = files.reduce((sum, f) => sum + f.size, 0) / (1024 * 1024);
  const overTotal = totalMb > MAX_TOTAL_MB;
  const canAnalyze = files.length > 0 && !hasOversized && !overTotal;

  const startUpload = () => {
    if (!canAnalyze) return;
    // Logged-in queue users: every upload (1 or N) goes through the queue so it
    // lands in My Analyses immediately as queued→running→done. Guests (no queue)
    // keep the inline single-doc path with on-page results.
    if (canMulti) { handleBatchUpload(); return; }
    handleFileSelect(files[0]);
  };

  const openFilePicker = () => fileInputRef.current?.click();

  return (
    <>
      {backendHealthy === false && (
        <HealthWarningBanner message={t('serviceUnavailable')} />
      )}
      {backendHealthy !== false && modelAvailable === false && (
        <HealthWarningBanner
          message={t('modelUnavailable')}
          variant="info"
          linkHref={`/${locale}/glossary`}
          linkText={t('modelUnavailableLinkText')}
        />
      )}

      <div className="flex flex-col flex-1">
        <AnimatePresence mode="wait">

          {/* ── Upload ─────────────────────────────────────────────── */}
          {viewState === 'upload' && (
            <motion.div
              key="upload"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              transition={{ duration: 0.3 }}
              style={{ maxWidth: 760, margin: '0 auto', width: '100%', padding: '32px 24px 56px' }}
            >
              <div style={{ textAlign: 'center', marginBottom: 22 }}>
                <h1 style={{ fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: 'var(--text-3xl)', margin: '0 0 8px', background: 'var(--gradient-brand-text)', WebkitBackgroundClip: 'text', backgroundClip: 'text', color: 'transparent' }}>
                  {t('uploadTitle')}
                </h1>
                <p style={{ color: 'var(--text-muted)', fontSize: 'var(--text-sm)', margin: 0 }}>{t('uploadDesc')}</p>
              </div>

              {/* Private mode */}
              <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 16 }}>
                <Tooltip content={t('privateMode.tooltip')}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-body)' }}>
                      <Lock width={16} height={16} style={{ color: 'var(--text-muted)' }} /> {t('privateMode.label')}
                    </span>
                    <Switch checked={privateMode} onCheckedChange={setPrivateMode} aria-label={t('privateMode.label')} />
                  </span>
                </Tooltip>
              </div>

              {/* Input mode */}
              <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 18 }}>
                <SegmentedControl
                  value={inputMode}
                  onChange={(v) => setInputMode(v as 'upload' | 'paste')}
                  ariaLabel={t('uploadTitle')}
                  options={[
                    { value: 'upload', label: t('inputTabUpload'), icon: <FileText width={15} height={15} /> },
                    { value: 'paste', label: t('inputTabPaste'), icon: <Type width={15} height={15} /> },
                  ]}
                />
              </div>

              {inputMode === 'upload' ? (
                <div
                  onClick={openFilePicker}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && openFilePicker()}
                  onDragEnter={(e) => { e.preventDefault(); setIsDragging(true); }}
                  onDragOver={(e) => e.preventDefault()}
                  onDragLeave={(e) => { e.preventDefault(); setIsDragging(false); }}
                  onDrop={(e) => { e.preventDefault(); setIsDragging(false); addFiles(e.dataTransfer.files); }}
                  style={{
                    borderRadius: 'var(--radius-2xl)',
                    border: `2px dashed ${isDragging ? 'var(--brand)' : 'var(--border-strong)'}`,
                    background: 'var(--surface-glass)', backdropFilter: 'blur(var(--glass-blur))',
                    padding: '48px 24px', textAlign: 'center', cursor: 'pointer',
                  }}
                >
                  <input ref={fileInputRef} type="file" accept={ACCEPT} multiple={canMulti} onChange={(e) => { addFiles(e.target.files || []); e.target.value = ''; }} style={{ display: 'none' }} />
                  <div style={{ display: 'inline-flex', marginBottom: 14 }}>
                    <span style={{ width: 56, height: 56, borderRadius: 'var(--radius-2xl)', background: 'var(--brand-soft)', display: 'grid', placeItems: 'center' }}>
                      <UploadCloud width={26} height={26} style={{ color: 'var(--brand)' }} />
                    </span>
                  </div>
                  <p style={{ margin: '0 0 4px', fontWeight: 600, color: 'var(--text-heading)' }}>{t('dragDrop')}</p>
                  <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}>
                    PDF, DOCX, PPTX or TXT · {canMulti ? `up to ${MAX_FILES} files, ${MAX_FILE_MB}MB each (${MAX_TOTAL_MB}MB total)` : `up to ${MAX_FILE_MB}MB`}
                  </p>

                  {!loggedIn && (
                    <p onClick={(e) => e.stopPropagation()} style={{
                      margin: '14px auto 0', display: 'inline-flex', alignItems: 'center', gap: 6, maxWidth: 'fit-content',
                      padding: '6px 12px', borderRadius: 999, background: 'var(--brand-soft)', border: '1px solid var(--brand-ring)',
                      fontSize: 'var(--text-xs)', color: 'var(--text-body)',
                    }}>
                      <Sparkles width={13} height={13} style={{ color: 'var(--brand)', flex: 'none' }} />
                      Guests analyze one document at a time.{' '}
                      <a href={`/${locale}/register`} onClick={(e) => e.stopPropagation()} style={{ color: 'var(--brand)', fontWeight: 700, textDecoration: 'underline' }}>Sign up</a>
                      {' '}to upload more.
                    </p>
                  )}

                  {fileError && (
                    <p style={{ margin: '12px 0 0', fontSize: 'var(--text-xs)', color: 'var(--status-danger)' }} onClick={(e) => e.stopPropagation()}>{fileError}</p>
                  )}

                  {files.length > 0 && (
                    <div onClick={(e) => e.stopPropagation()} style={{ display: 'flex', flexDirection: 'column', gap: 6, textAlign: 'start', maxWidth: 440, margin: '14px auto 0' }}>
                      {files.map((f, i) => {
                        const meta = fileTypeMeta(f.name);
                        const big = isOversized(f);
                        return (
                          <span key={i} style={{
                            display: 'flex', alignItems: 'center', gap: 8, fontSize: 'var(--text-xs)', color: big ? 'var(--status-danger)' : 'var(--text-body)',
                            background: 'var(--surface-card)', border: `1px solid ${big ? 'var(--status-danger)' : 'var(--border-subtle)'}`, borderRadius: 'var(--radius-lg)', padding: '6px 10px',
                          }}>
                            <span style={{ flex: 'none', width: 22, height: 22, borderRadius: 5, background: meta.bg, color: '#fff', display: 'grid', placeItems: 'center', fontSize: 7, fontWeight: 800, fontFamily: 'var(--font-heading)' }}>{meta.label}</span>
                            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{f.name}</span>
                            <span style={{ flex: 'none' }}>{formatFileSize(f.size)}{big ? ' — too large' : ''}</span>
                            <button type="button" onClick={() => removeFile(i)} title="Remove" style={{ flex: 'none', width: 18, height: 18, borderRadius: 999, border: 'none', background: 'var(--surface-muted)', color: 'var(--text-body)', display: 'grid', placeItems: 'center', cursor: 'pointer' }}><X width={11} height={11} /></button>
                          </span>
                        );
                      })}
                      {overTotal && !hasOversized && (
                        <p style={{ margin: '2px 0 0', fontSize: 'var(--text-xs)', color: 'var(--status-danger)' }}>Total size ({totalMb.toFixed(1)}MB) exceeds the {MAX_TOTAL_MB}MB limit.</p>
                      )}
                      <Button variant="primary" leadingIcon={<ScanSearch width={16} height={16} />} disabled={!canAnalyze} onClick={(e) => { e.stopPropagation(); startUpload(); }} style={{ marginTop: 4 }}>
                        {files.length > 1 ? `Analyze ${files.length} Files` : t('analyzePaper')}
                      </Button>
                    </div>
                  )}
                </div>
              ) : (
                <div style={{ borderRadius: 'var(--radius-2xl)', border: '2px solid var(--border-subtle)', background: 'linear-gradient(to bottom right, var(--surface-muted), var(--surface-glass))', padding: 20 }}>
                  <h3 style={{ margin: '0 0 4px', fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-heading)' }}>{t('pasteTitle')}</h3>
                  <p style={{ margin: '0 0 12px', fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}>{t('pasteDesc')}</p>
                  <Textarea
                    rows={7}
                    value={pastedText}
                    onChange={(e) => setPastedText(e.target.value)}
                    showCount
                    dir={pastedText.trim() ? 'auto' : isHebrew ? 'rtl' : 'ltr'}
                    placeholder={t('placeholder')}
                    aria-label={t('pasteTitle')}
                    footerRight={
                      <Button size="sm" onClick={handleAnalyzeRawText} disabled={pastedText.trim().length < 20}>
                        {t('analyzeBtn')}
                      </Button>
                    }
                  />
                </div>
              )}

              {/* Feature grid */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 12, marginTop: 18 }}>
                {[
                  { Icon: ScanSearch, title: t('features.smartDetection'), desc: t('features.smartDetectionDesc') },
                  { Icon: BarChart3, title: t('features.detailedReports'), desc: t('features.detailedReportsDesc') },
                  { Icon: ShieldCheck, title: t('features.privacyFirst'), desc: t('features.privacyFirstDesc') },
                ].map(({ Icon, title, desc }) => (
                  <div key={title} style={{ padding: 12, borderRadius: 'var(--radius-lg)', background: 'var(--surface-muted)', border: '1px solid var(--border-subtle)', textAlign: 'center' }}>
                    <Icon width={20} height={20} style={{ color: 'var(--brand)', margin: '0 auto 6px' }} />
                    <p style={{ margin: 0, fontWeight: 600, fontSize: 'var(--text-xs)', color: 'var(--text-heading)' }}>{title}</p>
                    <p style={{ margin: '2px 0 0', fontSize: 10, color: 'var(--text-muted)' }}>{desc}</p>
                  </div>
                ))}
              </div>

              {errorMessage && (
                <div dir={isHebrew ? 'rtl' : 'ltr'} style={{ marginTop: 16, padding: 16, borderRadius: 'var(--radius-lg)', background: 'var(--status-danger-bg)', border: '1px solid rgb(220 38 38 / 0.35)' }}>
                  <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--status-danger)' }}>{errorMessage}</p>
                </div>
              )}
            </motion.div>
          )}

          {/* ── Processing ─────────────────────────────────────────── */}
          {viewState === 'processing' && (
            <motion.div
              key="processing"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              transition={{ duration: 0.3 }}
              className="flex-1 flex items-center justify-center px-4"
            >
              <ProcessingAnimation
                fileName={fileName}
                stage={processingStage}
                translations={{
                  uploading: t('processing.uploading'),
                  uploadingDesc: t('processing.uploadingDesc'),
                  parsing: t('processing.parsing'),
                  parsingDesc: t('processing.parsingDesc'),
                  analyzing: t('processing.analyzing'),
                  analyzingDesc: t('processing.analyzingDesc'),
                  generating: t('processing.generating'),
                  generatingDesc: t('processing.generatingDesc'),
                  complete: t('processing.complete'),
                  completeDesc: t('processing.completeDesc'),
                }}
              />
            </motion.div>
          )}

          {/* ── Multi-file processing ──────────────────────────────── */}
          {viewState === 'multi-processing' && (
            <motion.div
              key="multi-processing"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              transition={{ duration: 0.3 }}
              className="flex-1"
            >
              <MultiProcessing
                count={files.length}
                historyHref={`/${locale}/history`}
                onUploadMore={() => { setFiles([]); setFileError(''); setViewState('upload'); }}
              />
            </motion.div>
          )}

          {/* ── Results ────────────────────────────────────────────── */}
          {viewState === 'results' && (
            <motion.div
              key="results"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.3 }}
            >
              <AnalysisReport
                fileName={fileName}
                privateMode={privateMode}
                score={score}
                flaggedChars={analysis.flaggedChars}
                totalChars={analysis.totalChars}
                totalIssues={totalIssues}
                wordCount={wordCount}
                counts={filteredCounts}
                results={filteredResults}
                isHebrew={isHebrew}
                selectedIndex={selectedResultIndex}
                onBack={handleReset}
                onDownload={handleExport}
                onShareToForum={loggedIn && forum ? () => setConfirmShareOpen(true) : undefined}
                onAnalyzeAnother={handleReset}
                onFindingClick={handleFindingClick}
              />
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      <AnnotationSidePanel
        annotation={selectedAnnotation}
        open={sidePanelOpen}
        onOpenChange={setSidePanelOpen}
        locale={locale}
        isPrivate={privateMode}
        runId={currentRunId}
      />

      <ConfirmDialog
        open={pendingNav !== null}
        title={t('leaveWarning.title')}
        description={t('leaveWarning.message')}
        confirmLabel={t('leaveWarning.leave')}
        cancelLabel={t('leaveWarning.stay')}
        variant="danger"
        onConfirm={confirmLeave}
        onCancel={() => setPendingNav(null)}
      />

      <ConfirmDialog
        open={confirmShareOpen && !sharing}
        title="Share this report with the community?"
        description="It will open in the Forum with the PDF report attached, ready for you to post."
        confirmLabel="Yes, share it"
        cancelLabel="Cancel"
        onConfirm={handleShareToForum}
        onCancel={() => setConfirmShareOpen(false)}
      />
    </>
  );
}
