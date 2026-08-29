import type { Annotation } from '@/components/AnnotatedText';
import type { Result } from '@/components/ResultCard';
import type { Severity } from '@/components/SeverityBadge';
import { toast } from 'sonner';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// L5: a citation url is provider-supplied; reject anything but http(s) (e.g.
// javascript:) before it can land in an href. Empty string is the existing
// "no url" convention downstream.
export const safeHttpUrl = (u?: string | null): string => (/^https?:\/\//i.test(u ?? '') ? (u as string) : '');

// Fetch wrapper that handles 401 responses with toast and redirect
export async function fetchWithAuth(
  url: string,
  options: RequestInit = {}
): Promise<Response> {
  const token = typeof window !== 'undefined'
    ? localStorage.getItem('auth_token')
    : null;

  const response = await fetch(url, {
    ...options,
    headers: {
      ...options.headers,
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });

  if (response.status === 401) {
    // Clear auth state
    if (typeof window !== 'undefined') {
      localStorage.removeItem('auth_token');
      localStorage.removeItem('auth_token_expiry');

      // Show toast
      toast.error('Session expired. Please log in again.');

      // Get current locale from URL
      const pathParts = window.location.pathname.split('/');
      const locale = pathParts[1] === 'he' ? 'he' : 'en';

      // Redirect with return URL
      const returnUrl = encodeURIComponent(window.location.pathname);
      window.location.href = `/${locale}/login?returnUrl=${returnUrl}`;
    }

    throw new Error('Session expired');
  }

  return response;
}

// CONTRACT-WS-TICKET (M6): mint a short-TTL ws ticket instead of passing the
// long-lived bearer token in a WebSocket URL (logged by proxies/CDNs).
// Returns null on failure; fetchWithAuth already redirects to login on 401.
export async function fetchWsTicket(): Promise<string | null> {
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/admin/ws-ticket`, { method: 'POST' });
  if (!response.ok) return null;
  const data = await response.json();
  return data.ticket as string;
}

// Types matching backend response
interface BackendIssue {
  type: string;
  severity: string;
  description: string;
  suggestion?: string;
  inclusive_sentence?: string;
  flagged_text?: string;
  phrase?: string;
  start?: number;
  end?: number;
  confidence?: number;
  citation?: { name: string; url?: string | null; publisher?: string | null } | null;
}

interface BackendAnalysisResponse {
  original_text: string;
  analysis_status: string;
  issues_found: BackendIssue[];
  corrected_text?: string;
  note?: string;
  analysis_mode?: 'llm';
  run_id?: string;
  score?: number | null;
  flagged_chars?: number | null;
  total_chars?: number | null;
}

// Frontend analysis result
export interface AnalysisResult {
  annotations: Annotation[];
  results: Result[];
  counts: Record<Severity, number>;
  originalText: string;
  correctedText?: string;
  analysisMode?: 'llm';
  runId?: string;
  /** Backend-computed clean-text score (% of chars not flagged, union of spans). */
  score?: number | null;
  flaggedChars?: number | null;
  totalChars?: number | null;
}

// Map backend severity to frontend severity
function mapSeverity(backendSeverity: string): Severity {
  // Normalize: lowercase + collapse spaces to underscores so that LLM values
  // like "Potentially Offensive" match the snake_case keys below.
  const normalized = backendSeverity.toLowerCase().replace(/\s+/g, '_');
  const severityMap: Record<string, Severity> = {
    'low': 'outdated',
    'medium': 'biased',
    'high': 'potentially_offensive',
    'critical': 'factually_incorrect',
    'outdated': 'outdated',
    'biased': 'biased',
    'potentially_offensive': 'potentially_offensive',
    'factually_incorrect': 'factually_incorrect',
    'gender_bias': 'biased',
    'medicalization': 'outdated',
  };
  return severityMap[normalized] || 'biased';
}

// Find all occurrences of a phrase in text
function findOccurrences(text: string, phrase: string): Array<{ start: number; end: number }> {
  const occurrences: Array<{ start: number; end: number }> = [];
  const lowerText = text.toLowerCase();
  const lowerPhrase = phrase.toLowerCase();
  let idx = 0;

  while (idx !== -1) {
    idx = lowerText.indexOf(lowerPhrase, idx);
    if (idx !== -1) {
      occurrences.push({ start: idx, end: idx + phrase.length });
      idx += phrase.length;
    }
  }

  return occurrences;
}

// Transform backend response to frontend format
function transformResponse(response: BackendAnalysisResponse, inputText: string): AnalysisResult {
  const annotations: Annotation[] = [];
  const results: Result[] = [];
  const counts: Record<Severity, number> = {
    outdated: 0,
    biased: 0,
    potentially_offensive: 0,
    factually_incorrect: 0,
  };

  // No confidence filter here: the backend already guarantees confidence>0
  // when set (HybridDetector drops null/zero-confidence issues server-side;
  // MockLLM always sets 1.0), and downstream UI treats a missing confidence
  // as "keep" — filtering it out here would silently drop valid findings.
  for (const issue of response.issues_found) {
    const severity = mapSeverity(issue.severity || issue.type);
    // phrase: use the specific flagged phrase from the LLM; fall back to the
    // text slice (start/end), then flagged_text only as a last resort since
    // flagged_text is now the full chunk context, not the individual phrase.
    const phrase =
      issue.phrase ||
      (issue.start !== undefined && issue.end !== undefined
        ? inputText.slice(issue.start, issue.end)
        : null) ||
      issue.type ||
      'Issue';

    // FR-A7: a reference is shown only when the provider supplied a citation;
    // findings without one render as unverified.
    const references = issue.citation
      ? [{ label: issue.citation.name, url: safeHttpUrl(issue.citation.url) }]
      : [];

    // Add to results (unique per phrase text — one result card per distinct problematic term)
    const existingResult = results.find(r => r.phrase.toLowerCase() === phrase.toLowerCase());
    if (!existingResult) {
      results.push({
        phrase,
        severity,
        category: issue.type || undefined,
        explanation: issue.description,
        suggestion: issue.suggestion,
        references,
      });
    }

    // Find occurrences in text and create annotations
    if (issue.start !== undefined && issue.end !== undefined) {
      annotations.push({
        start: issue.start,
        end: issue.end,
        severity,
        label: inputText.slice(issue.start, issue.end) || phrase,
        category: issue.type,
        explanation: issue.description,
        suggestion: issue.suggestion,
        inclusive_sentence: issue.inclusive_sentence,
        confidence: issue.confidence,
        references,
      });
      counts[severity] += 1;
    } else {
      // Fall back to text search when offsets are missing
      const occurrences = findOccurrences(inputText, phrase);
      for (const occ of occurrences) {
        annotations.push({
          start: occ.start,
          end: occ.end,
          severity,
          label: phrase,
          category: issue.type,
          explanation: issue.description,
          suggestion: issue.suggestion,
          confidence: issue.confidence,
          references,
        });
        counts[severity] += 1;
      }
    }
  }

  const matchedResults = results.filter(result =>
    annotations.some(
      a =>
        a.label.toLowerCase() === result.phrase.toLowerCase() ||
        a.label.toLowerCase().includes(result.phrase.toLowerCase()) ||
        result.phrase.toLowerCase().includes(a.label.toLowerCase()),
    ),
  );

  return {
    annotations,
    results: matchedResults,
    counts,
    originalText: response.original_text,
    correctedText: response.corrected_text,
    analysisMode: response.analysis_mode,
    runId: response.run_id,
    score: response.score ?? null,
    flaggedChars: response.flagged_chars ?? null,
    totalChars: response.total_chars ?? null,
  };
}

export interface BboxAnnotation {
  start: number;
  end: number;
  page: number;
  bbox: { l: number; t: number; r: number; b: number };
}

export interface PageSize {
  width: number;
  height: number;
}

export interface FileMetadata {
  filename: string;
  mimeType: string;
  inputType: 'pdf' | 'docx' | 'pptx' | 'txt';
  pageCount: number;
  title?: string | null;
  author?: string | null;
  detectedLanguage?: string | null;
  fileStorageRef?: string | null;
  chunks?: string[] | null;
}

export interface UploadResult extends FileMetadata {
  text: string;
  chunks?: string[] | null;
  bboxAnnotations?: BboxAnnotation[] | null;
  pageSizes?: Record<string, PageSize> | null;
  markdownText?: string | null;
}

// Thrown when the user deliberately cancels a running analysis (vs. a timeout)
export class AnalysisCancelledError extends Error {
  constructor() {
    super('Analysis cancelled');
    this.name = 'AnalysisCancelledError';
  }
}

// Main API function
export async function analyzeText(
  text: string,
  options?: {
    language?: 'en' | 'he' | 'auto';
    privateMode?: boolean;
    useAuth?: boolean;
    fileMeta?: FileMetadata;
    /** External cancellation (e.g. user navigates away mid-analysis) */
    signal?: AbortSignal;
  }
): Promise<AnalysisResult> {
  const fetchFn = options?.useAuth ? fetchWithAuth : fetch;
  const meta = options?.fileMeta;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 4 * 60 * 1000); // 4 min safety cap
  // Relay external cancellation into the fetch's own controller
  const onExternalAbort = () => controller.abort();
  if (options?.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener('abort', onExternalAbort, { once: true });
  }

  let response: Response;
  try {
    response = await fetchFn(`${API_BASE_URL}/api/v1/analysis/analyze`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      signal: controller.signal,
      body: JSON.stringify({
        text,
        language: options?.language || 'auto',
        private_mode: options?.privateMode ?? true,
        input_type: meta?.inputType ?? null,
        original_filename: meta?.filename ?? null,
        mime_type: meta?.mimeType ?? null,
        page_count: meta?.pageCount ?? null,
        title: meta?.title ?? null,
        author: meta?.author ?? null,
        detected_language: meta?.detectedLanguage ?? null,
        file_storage_ref: meta?.fileStorageRef ?? null,
        chunks: meta?.chunks ?? null,
      }),
    });
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      if (options?.signal?.aborted) {
        throw new AnalysisCancelledError();
      }
      throw new Error('Analysis timed out. The server is taking too long — please try again.');
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
    options?.signal?.removeEventListener('abort', onExternalAbort);
  }

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`Analysis failed: ${response.status} - ${errorText}`);
  }

  const data: BackendAnalysisResponse = await response.json();
  return transformResponse(data, text);
}

function _extToInputType(filename: string): FileMetadata['inputType'] {
  const ext = filename.split('.').pop()?.toLowerCase();
  if (ext === 'pdf') return 'pdf';
  if (ext === 'docx') return 'docx';
  if (ext === 'pptx') return 'pptx';
  return 'txt';
}

// Upload file and get extracted text + all Docling metadata.
// privateMode: the backend skips blob storage entirely for the original file.
export async function uploadFile(
  file: File,
  signal?: AbortSignal,
  privateMode?: boolean,
): Promise<UploadResult> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('private_mode', String(privateMode ?? false));

  let response: Response;
  try {
    response = await fetchWithAuth(`${API_BASE_URL}/api/v1/ingestion/upload`, {
      method: 'POST',
      body: formData,
      signal,
    });
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw new AnalysisCancelledError();
    }
    throw err;
  }

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`Upload failed: ${response.status} - ${errorText}`);
  }

  const data = await response.json();
  return {
    text: data.full_text || data.text_preview || '',
    filename: data.filename,
    mimeType: file.type,
    inputType: _extToInputType(data.filename),
    pageCount: data.page_count,
    title: data.title ?? null,
    author: data.author ?? null,
    detectedLanguage: data.detected_language ?? null,
    fileStorageRef: data.file_storage_ref ?? null,
    chunks: data.chunks ?? null,
    bboxAnnotations: data.bbox_annotations ?? null,
    pageSizes: data.page_sizes ?? null,
    markdownText: data.markdown_text ?? null,
  };
}

// Multi-document intake (Epic B queue). Uploads N files to the existing
// batch endpoint, which extracts each synchronously and enqueues one analysis
// job per document. Returns the created jobs; progress is tracked in My Analyses.
export interface BatchJob {
  job_id: string;
  document_id: string;
  filename: string;
  doc_length: number;
  urgent: boolean;
}

export interface BatchUploadResult {
  count: number;
  jobs: BatchJob[];
  skipped?: { filename: string; reason: string }[];
}

export async function uploadBatch(
  files: File[],
  signal?: AbortSignal,
): Promise<BatchUploadResult> {
  const formData = new FormData();
  for (const file of files) formData.append('files', file);

  let response: Response;
  try {
    response = await fetchWithAuth(`${API_BASE_URL}/api/v1/ingestion/upload/batch`, {
      method: 'POST',
      body: formData,
      signal,
    });
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw new AnalysisCancelledError();
    }
    throw err;
  }

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`Batch upload failed: ${response.status} - ${errorText}`);
  }

  return response.json();
}

export interface HistoryEntry {
  run_id: string;
  document_id: string;
  title: string | null;
  filename: string | null;
  input_type: string;
  language: string | null;
  page_count: number | null;
  analyzed_at: string | null;
  runtime_ms: number | null;
  findings_count: number;
  findings_low: number;
  findings_medium: number;
  findings_high: number;
  /** Stored clean-text score; null for runs predating the score column. */
  score: number | null;
}

export interface HistoryKPIs {
  total_analyses: number;
  total_findings: number;
  avg_issues_per_doc: number;
  findings_low: number;
  findings_medium: number;
  findings_high: number;
}

export interface HistoryResponse {
  kpis: HistoryKPIs;
  analyses: HistoryEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface FindingDetail {
  finding_id: string;
  /** The signed-in caller's own vote on this finding, if they already cast one. */
  my_vote?: 'up' | 'down' | null;
  category: string;
  severity: 'low' | 'medium' | 'high';
  start_idx: number;
  end_idx: number;
  confidence: number | null;
  explanation: string | null;
  excerpt: string | null;
  suggestion: string | null;
  citation: { name: string; url: string | null } | null;
}

export interface AnalysisDetail extends HistoryEntry {
  status: string;
  findings: FindingDetail[];
  /** Stored document text — present only when requested with includeText. */
  text?: string | null;
}

// Store the generated report PDF server-side (blob storage) so signed-in
// users can re-download it later from My Analyses.
export async function uploadReportPdf(runId: string, pdf: Blob): Promise<void> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/users/me/history/${runId}/report`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/pdf' },
      body: pdf,
    }
  );
  if (!response.ok) throw new Error(`Failed to store report: ${response.status}`);
}

export async function downloadReportPdf(runId: string): Promise<Blob> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/users/me/history/${runId}/report`
  );
  if (!response.ok) throw new Error(`Report not available: ${response.status}`);
  return response.blob();
}

export async function getAnalysisDetail(runId: string, opts?: { includeText?: boolean }): Promise<AnalysisDetail> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/users/me/history/${runId}${opts?.includeText ? '?include_text=true' : ''}`
  );
  if (!response.ok) throw new Error(`Failed to load analysis: ${response.status}`);
  return response.json();
}

export async function deleteAnalysis(runId: string): Promise<void> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/users/me/history/${runId}`,
    { method: 'DELETE' }
  );
  if (!response.ok) throw new Error(`Failed to delete analysis: ${response.status}`);
}

export async function getHistory(limit = 50, offset = 0): Promise<HistoryResponse> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/users/me/history?limit=${limit}&offset=${offset}`
  );
  if (!response.ok) {
    throw new Error(`Failed to load history: ${response.status}`);
  }
  return response.json();
}

// ── Personal dashboard (T-A2.2) ─────────────────────────────────────────────

export interface DocumentReport {
  run_id: string;
  status: string | null;
  started_at: string | null;
  finished_at: string | null;
  findings_count: number;
}

export interface MyDocument {
  document_id: string;
  title: string | null;
  filename: string | null;
  input_type: string;
  language: string | null;
  page_count: number | null;
  created_at: string | null;
  // Seam for T-B1.2: mirrors the latest report's status today; will be
  // re-sourced from the queue (analysis_jobs.status) without a shape change.
  status: string | null;
  /** Why the latest job failed (null unless status is 'failed'/'cancelled'). */
  error: string | null;
  reports: DocumentReport[];
}

export interface MyDocumentsResponse {
  documents: MyDocument[];
  total: number;
}

export async function getMyDocuments(): Promise<MyDocumentsResponse> {
  const response = await fetchWithAuth(`${API_BASE_URL}/api/v1/documents`);
  if (!response.ok) {
    throw new Error(`Failed to load documents: ${response.status}`);
  }
  return response.json();
}

// Queue actions (Epic B, queue-gated). Re-queue a failed document, or cancel
// the active job of a queued/running one.
export interface QueueJobResult {
  document_id: string;
  job_id: string;
  status: string;
}

export async function reanalyzeDocument(documentId: string): Promise<QueueJobResult> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/documents/${documentId}/reanalyze`,
    { method: 'POST' }
  );
  if (!response.ok) throw new Error(`Failed to re-analyze document: ${response.status}`);
  return response.json();
}

export async function cancelDocument(documentId: string): Promise<QueueJobResult> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/documents/${documentId}/cancel`,
    { method: 'POST' }
  );
  if (!response.ok) throw new Error(`Failed to cancel document: ${response.status}`);
  return response.json();
}

// Hard-delete a document now (DB + blobs) — used for cancelled docs the 24h
// purge hasn't reclaimed yet.
export async function deleteDocument(documentId: string): Promise<void> {
  const response = await fetchWithAuth(
    `${API_BASE_URL}/api/v1/documents/${documentId}`,
    { method: 'DELETE' }
  );
  if (!response.ok) throw new Error(`Failed to delete document: ${response.status}`);
}

export interface FeedbackPayload {
  vote: 'up' | 'down';
  flaggedText: string;
  severity: string;
  startIdx: number;
  endIdx: number;
  findingId?: string;
  runId?: string;
  comment?: string;
}

export async function submitFeedback(payload: FeedbackPayload): Promise<void> {
  try {
    await fetchWithAuth(`${API_BASE_URL}/api/v1/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        vote: payload.vote,
        flagged_text: payload.flaggedText,
        severity: payload.severity,
        start_idx: payload.startIdx,
        end_idx: payload.endIdx,
        finding_id: payload.findingId ?? null,
        run_id: payload.runId ?? null,
        comment: payload.comment ?? null,
      }),
    });
  } catch {
    // Feedback is best-effort — silently swallow errors
  }
}

// NFR-X9 capability check. UI gates P2-only features (queue, forum) on this
// single backend source of truth — flag off means the unchanged baseline
// product, flag on is purely additive.
export interface AppConfig {
  queue: boolean;
  forum: boolean;
}

export async function getConfig(): Promise<AppConfig> {
  const response = await fetch(`${API_BASE_URL}/api/v1/config`);
  if (!response.ok) throw new Error(`Failed to load config: ${response.status}`);
  return response.json();
}

// Health check
// Hits the backend's /health endpoint (not "/", which behind the nginx edge
// belongs to the frontend SPA). Returns true when the API + DB are healthy.
export async function healthCheck(): Promise<boolean> {
  try {
    const response = await fetch(`${API_BASE_URL}/health`);
    const data = await response.json();
    return data.status === 'healthy';
  } catch {
    return false;
  }
}

export interface ModelHealthResult {
  available: boolean;
  model: string;
  responseTimeMs: number | null;
  circuitBreaker: 'closed' | 'open' | 'half_open';
  error?: string;
}

// Check vLLM model availability and circuit breaker state
export async function modelHealthCheck(): Promise<ModelHealthResult> {
  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/health/model`);
    const data = await response.json();
    return {
      available: data.status === 'available',
      model: data.model,
      responseTimeMs: data.response_time_ms ?? null,
      circuitBreaker: data.circuit_breaker,
      error: data.error,
    };
  } catch {
    return {
      available: false,
      model: 'unknown',
      responseTimeMs: null,
      circuitBreaker: 'open',
      error: 'Could not reach backend',
    };
  }
}
