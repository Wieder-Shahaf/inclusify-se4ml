import { analyzeText } from './client';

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
