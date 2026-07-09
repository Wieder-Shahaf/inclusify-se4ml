import { analyzeText, uploadBatch } from './client';

/**
 * Bug #51: mock-provider findings (confidence always 1.0) and any legitimate
 * finding whose confidence the backend didn't report were being silently
 * dropped by a redundant confidence filter in transformResponse. The backend
 * already guarantees confidence>0 whenever it's set (HybridDetector drops
 * null/zero-confidence issues server-side; MockLLM always sets 1.0), so the
 * frontend must not re-filter and must treat a missing confidence as "keep".
 */
describe('analyzeText — confidence handling (regression #51)', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    global.fetch = originalFetch;
  });

  function mockAnalyzeResponse(issues: Array<Record<string, unknown>>) {
    global.fetch = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        original_text: 'irrelevant',
        analysis_status: 'Success',
        issues_found: issues,
        analysis_mode: 'llm',
      }),
    }) as unknown as typeof fetch;
  }

  it('renders findings with high (mock-style) confidence — does not drop confidence=1.0', async () => {
    mockAnalyzeResponse([
      {
        type: 'outdated_term',
        severity: 'outdated',
        description: "flagged by the mock provider.",
        phrase: 'sexual preference',
        start: 0,
        end: 18,
        confidence: 1.0,
      },
    ]);

    const result = await analyzeText('sexual preference matters');

    expect(result.annotations).toHaveLength(1);
    expect(result.counts.outdated).toBe(1);
  });

  it('renders findings that have no confidence field at all', async () => {
    mockAnalyzeResponse([
      {
        type: 'biased_framing',
        severity: 'biased',
        description: 'flagged',
        phrase: 'homosexual lifestyle',
        start: 0,
        end: 21,
        // confidence intentionally omitted
      },
    ]);

    const result = await analyzeText('homosexual lifestyle described');

    expect(result.annotations).toHaveLength(1);
    expect(result.counts.biased).toBe(1);
  });

  it('renders all 8 fixture-style mock findings (qa/analysis-fixture.txt shape)', async () => {
    const phrases = [
      'sexual preference', 'homosexual lifestyle', 'transgendered', 'sex change',
      'born a man', 'born a woman', 'העדפה מינית', 'שינוי מין',
    ];
    const text = phrases.join(' | ');
    const issues = phrases.map((phrase) => {
      const start = text.indexOf(phrase);
      return {
        type: 'outdated_term',
        severity: 'outdated',
        description: `'${phrase}' flagged by the mock provider.`,
        phrase,
        start,
        end: start + phrase.length,
        confidence: 1.0,
      };
    });
    mockAnalyzeResponse(issues);

    const result = await analyzeText(text);

    expect(result.annotations).toHaveLength(8);
  });
});

/**
 * #51 QA sweep: the backend's POST /upload/batch (N files -> N queued jobs,
 * +urgent) worked correctly but had no frontend caller at all. These cover
 * the new uploadBatch() client function's request shape and error handling.
 */
describe('uploadBatch (dashboard multi-upload, #51)', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('sends all files plus client_id and urgent as multipart form fields', async () => {
    let capturedBody: FormData | undefined;
    global.fetch = jest.fn().mockImplementation((_url: string, init?: RequestInit) => {
      capturedBody = init?.body as FormData;
      return Promise.resolve({
        ok: true,
        json: async () => ({
          count: 2,
          jobs: [
            { job_id: '1', document_id: 'd1', filename: 'a.txt', doc_length: 10, urgent: true },
            { job_id: '2', document_id: 'd2', filename: 'b.pdf', doc_length: 20, urgent: true },
          ],
        }),
      });
    }) as unknown as typeof fetch;

    const fileA = new File(['hello'], 'a.txt', { type: 'text/plain' });
    const fileB = new File(['world'], 'b.pdf', { type: 'application/pdf' });

    const result = await uploadBatch([fileA, fileB], { clientId: 'user-123', urgent: true });

    expect(result.count).toBe(2);
    expect(result.jobs).toHaveLength(2);
    expect(capturedBody).toBeInstanceOf(FormData);
    expect(capturedBody!.getAll('files')).toHaveLength(2);
    expect(capturedBody!.get('client_id')).toBe('user-123');
    expect(capturedBody!.get('urgent')).toBe('true');
  });

  it('defaults client_id to "anonymous" and urgent to false when not provided', async () => {
    let capturedBody: FormData | undefined;
    global.fetch = jest.fn().mockImplementation((_url: string, init?: RequestInit) => {
      capturedBody = init?.body as FormData;
      return Promise.resolve({ ok: true, json: async () => ({ count: 1, jobs: [] }) });
    }) as unknown as typeof fetch;

    await uploadBatch([new File(['x'], 'x.txt', { type: 'text/plain' })]);

    expect(capturedBody!.get('client_id')).toBe('anonymous');
    expect(capturedBody!.get('urgent')).toBe('false');
  });

  it('throws a clear error when the batch request fails (e.g. one invalid file)', async () => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: false,
      status: 400,
      text: async () => 'Unsupported file format: bad.exe',
    }) as unknown as typeof fetch;

    await expect(
      uploadBatch([new File(['x'], 'bad.exe')])
    ).rejects.toThrow(/Batch upload failed: 400/);
  });
});
