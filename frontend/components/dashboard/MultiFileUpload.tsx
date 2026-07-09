'use client';

import { useCallback, useRef, useState } from 'react';
import { mutate } from 'swr';
import { UploadCloud, X, Loader2, AlertCircle } from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { uploadBatch } from '@/lib/api/client';
import { cn } from '@/lib/utils';

// 50MB matches the backend's MAX_FILE_SIZE (ingestion/router.py); the batch
// endpoint rejects the *whole* request on the first oversized/unsupported
// file, so we validate client-side first to avoid that all-or-nothing trip.
const MAX_FILE_SIZE = 50 * 1024 * 1024;
const VALID_EXTENSIONS = ['pdf', 'docx', 'pptx', 'txt'];
const ACCEPTED_EXTENSIONS = '.pdf,.docx,.pptx,.txt';

function fileExtension(name: string): string {
  return name.toLowerCase().split('.').pop() || '';
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// Multi-document queue upload (T-B4.1) — gated on config.queue by the caller.
// Wires the dashboard to POST /api/v1/ingestion/upload/batch, which already
// works server-side (N files -> N queued analysis_jobs) but had no UI entry
// point at all before this (#51 QA sweep).
export default function MultiFileUpload({ locale }: { locale: string }) {
  const isHe = locale === 'he';
  const { user } = useAuth();
  const [files, setFiles] = useState<File[]>([]);
  const [urgent, setUrgent] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const t = {
    title: isHe ? 'העלאת מספר מסמכים לתור' : 'Upload multiple documents to the queue',
    desc: isHe
      ? 'הוסיפו כמה מסמכים בבת אחת — כל אחד יקבל דוח נפרד ברגע שיעובד'
      : 'Add several documents at once — each gets its own report as it\'s processed',
    dragDrop: isHe ? 'גררו קבצים לכאן או לחצו לבחירה (PDF, DOCX, PPTX, TXT)' : 'Drag files here or click to browse (PDF, DOCX, PPTX, TXT)',
    urgent: isHe ? 'סמנו קבוצה זו כדחופה' : 'Mark this batch as urgent',
    submit: (n: number) => (isHe ? `העלאת ${n} קבצים לתור` : `Upload ${n} file${n === 1 ? '' : 's'} to queue`),
    uploading: isHe ? 'מעלה...' : 'Uploading...',
    remove: isHe ? 'הסרה' : 'Remove',
    fileTypeError: isHe ? 'יש להעלות קובצי PDF, DOCX, PPTX או TXT בלבד' : 'Only PDF, DOCX, PPTX, or TXT files are supported',
    fileSizeError: isHe ? 'גודל כל קובץ חייב להיות פחות מ-50MB' : 'Each file must be under 50MB',
  };

  const addFiles = useCallback((incoming: FileList | File[]) => {
    setError(null);
    const accepted: File[] = [];
    for (const file of Array.from(incoming)) {
      if (!VALID_EXTENSIONS.includes(fileExtension(file.name))) {
        setError(t.fileTypeError);
        continue;
      }
      if (file.size > MAX_FILE_SIZE) {
        setError(t.fileSizeError);
        continue;
      }
      accepted.push(file);
    }
    if (accepted.length > 0) {
      setFiles((prev) => [...prev, ...accepted]);
    }
  }, [t.fileTypeError, t.fileSizeError]);

  const handleInputChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) addFiles(e.target.files);
    e.target.value = '';
  }, [addFiles]);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files.length > 0) addFiles(e.dataTransfer.files);
  }, [addFiles]);

  const removeFile = useCallback((index: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  }, []);

  const handleSubmit = useCallback(async () => {
    if (files.length === 0) return;
    setIsUploading(true);
    setError(null);
    try {
      await uploadBatch(files, { clientId: user?.id ?? 'anonymous', urgent });
      setFiles([]);
      setUrgent(false);
      await mutate('my-documents');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setIsUploading(false);
    }
  }, [files, urgent, user]);

  return (
    <div className="mb-6 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5">
      <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-300">{t.title}</h2>
      <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 mb-3">{t.desc}</p>

      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click();
        }}
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={cn(
          'flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-6 text-center cursor-pointer transition-colors',
          isDragging
            ? 'border-pride-purple bg-pride-purple/5'
            : 'border-slate-200 dark:border-slate-700 hover:border-pride-purple/50',
        )}
        aria-label={t.dragDrop}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPTED_EXTENSIONS}
          onChange={handleInputChange}
          className="hidden"
        />
        <UploadCloud className="w-6 h-6 text-slate-400" />
        <span className="text-xs text-slate-500 dark:text-slate-400">{t.dragDrop}</span>
      </div>

      {error && (
        <div className="mt-3 flex items-center gap-2 text-xs text-red-600 dark:text-red-400">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          {error}
        </div>
      )}

      {files.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {files.map((file, i) => (
            <li
              key={`${file.name}-${i}`}
              className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 dark:bg-slate-800 px-3 py-1.5 text-xs"
            >
              <span className="truncate text-slate-700 dark:text-slate-300">{file.name}</span>
              <span className="shrink-0 text-slate-400">{formatFileSize(file.size)}</span>
              <button
                type="button"
                onClick={() => removeFile(i)}
                aria-label={`${t.remove} ${file.name}`}
                className="shrink-0 rounded p-0.5 hover:bg-slate-200 dark:hover:bg-slate-700"
              >
                <X className="w-3.5 h-3.5 text-slate-400" />
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4 flex items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={urgent}
            onChange={(e) => setUrgent(e.target.checked)}
            className="rounded border-slate-300 dark:border-slate-600 text-pride-purple focus:ring-pride-purple"
          />
          {t.urgent}
        </label>

        <button
          type="button"
          onClick={handleSubmit}
          disabled={files.length === 0 || isUploading}
          className="btn-primary inline-flex items-center gap-2 px-4 py-2 text-sm disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {isUploading && <Loader2 className="w-4 h-4 animate-spin" />}
          {isUploading ? t.uploading : t.submit(files.length)}
        </button>
      </div>
    </div>
  );
}
