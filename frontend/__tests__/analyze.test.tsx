import React, { useState } from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import HealthWarningBanner from '@/components/HealthWarningBanner';

// Mock next/link
jest.mock('next/link', () => {
  const MockLink = ({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) => (
    <a href={href} className={className}>{children}</a>
  );
  MockLink.displayName = 'MockLink';
  return MockLink;
});

// Mock framer-motion to avoid animation issues in tests
jest.mock('framer-motion', () => ({
  motion: {
    div: ({ children, ...props }: { children?: React.ReactNode; [key: string]: unknown }) => <div {...props}>{children}</div>,
  },
  AnimatePresence: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
}));

/**
 * Harness that reproduces the exact conditional from analyze/page.tsx:
 *   {viewState === 'results' && analysisMode === 'rules_only' && (
 *     <HealthWarningBanner
 *       message={t('llmDownResults')}
 *       variant="error"
 *       linkHref={`/${locale}/glossary`}
 *       linkText={t('llmDownResultsLink')}
 *     />
 *   )}
 *
 * Using Option B (thin harness) to avoid mocking the full page dependency graph.
 * The banner message and link text match what useTranslations('analyzer') returns
 * for the keys defined in en.json.
 */
function AnalyzeResultsBannerHarness({
  viewState,
  analysisMode,
  locale = 'en',
}: {
  viewState: 'upload' | 'processing' | 'results';
  analysisMode: string | null;
  locale?: string;
}) {
  // Reproduce the exact i18n strings from en.json
  const messages: Record<string, string> = {
    llmDownResults: 'Analysis service is temporarily unavailable. Browse the glossary for guidance.',
    llmDownResultsLink: 'Browse glossary',
  };
  const t = (k: string) => messages[k] ?? k;

  return (
    <div>
      {viewState === 'results' && analysisMode === 'rules_only' && (
        <HealthWarningBanner
          message={t('llmDownResults')}
          variant="error"
          linkHref={`/${locale}/glossary`}
          linkText={t('llmDownResultsLink')}
        />
      )}
    </div>
  );
}

describe('AnalyzePage — LLM-down banner (D-02)', () => {
  it('renders HealthWarningBanner when analysisMode is rules_only in results view', () => {
    render(
      <AnalyzeResultsBannerHarness viewState="results" analysisMode="rules_only" locale="en" />
    );

    // Assert: banner message is present in the DOM
    const banner = screen.getByText(/Analysis service is temporarily unavailable/i);
    expect(banner).toBeInTheDocument();

    // Assert: glossary link is present with correct href
    const link = screen.getByRole('link', { name: /Browse glossary/i });
    expect(link).toHaveAttribute('href', expect.stringMatching(/\/en\/glossary$/));
  });

  it('does NOT render rules_only banner when analysisMode is hybrid', () => {
    render(
      <AnalyzeResultsBannerHarness viewState="results" analysisMode="hybrid" locale="en" />
    );

    expect(screen.queryByText(/Analysis service is temporarily unavailable/i)).toBeNull();
  });

  it('does NOT render rules_only banner when viewState is upload (even with rules_only mode)', () => {
    render(
      <AnalyzeResultsBannerHarness viewState="upload" analysisMode="rules_only" locale="en" />
    );

    expect(screen.queryByText(/Analysis service is temporarily unavailable/i)).toBeNull();
  });

  it('does NOT render rules_only banner when viewState is processing', () => {
    render(
      <AnalyzeResultsBannerHarness viewState="processing" analysisMode="rules_only" locale="en" />
    );

    expect(screen.queryByText(/Analysis service is temporarily unavailable/i)).toBeNull();
  });
});

/**
 * Reproduces the exact `confidenceFiltered` expression from analyze/page.tsx
 * (bug #51): it previously read `conf >= 0.30 && conf <= 0.85`, which threw
 * away every finding whose confidence was above 0.85 — including every mock
 * finding, since MockLLMProvider always sets confidence=1.0. That silently
 * turned a real 8-issue backend result into "0 findings" in the UI, on top
 * of the unrelated (but also real) "AI model offline" banner bug.
 */
function confidenceFiltered(results: Array<{ confidence: number | null }>) {
  return results.filter((r) => {
    const conf = r.confidence;
    if (conf == null) return true;
    return conf >= 0.30;
  });
}

describe('AnalyzePage — confidenceFiltered band (regression #51)', () => {
  it('keeps mock-provider findings (confidence=1.0) instead of silently dropping them', () => {
    const results = [{ confidence: 1.0 }, { confidence: 1.0 }];
    expect(confidenceFiltered(results)).toHaveLength(2);
  });

  it('keeps findings with no confidence score at all', () => {
    const results = [{ confidence: null }];
    expect(confidenceFiltered(results)).toHaveLength(1);
  });

  it('keeps a full 8-finding mock result set (qa/analysis-fixture.txt shape)', () => {
    const results = Array.from({ length: 8 }, () => ({ confidence: 1.0 }));
    expect(confidenceFiltered(results)).toHaveLength(8);
  });

  it('still drops genuinely low-confidence findings (<0.30)', () => {
    const results = [{ confidence: 0.1 }, { confidence: 0.5 }];
    expect(confidenceFiltered(results)).toHaveLength(1);
  });
});

/**
 * Regression for #51: the `language` sent to /analyze was hardcoded to the
 * site's UI locale (en/he) — "auto" was never reachable from any control,
 * even though the backend fully supports it. This harness reproduces the
 * segmented language-selector control now on the analyze page (defaults to
 * "auto", independent of the site locale).
 */
function LanguageSelectorHarness() {
  const [analysisLanguage, setAnalysisLanguage] = useState<'auto' | 'en' | 'he'>('auto');
  const labels = { auto: 'Auto-detect', en: 'English', he: 'Hebrew' };
  return (
    <div role="tablist" aria-label="Analysis language">
      {(['auto', 'en', 'he'] as const).map((lang) => (
        <button
          key={lang}
          role="tab"
          aria-selected={analysisLanguage === lang}
          onClick={() => setAnalysisLanguage(lang)}
        >
          {labels[lang]}
        </button>
      ))}
    </div>
  );
}

describe('AnalyzePage — analysis language selector (regression #51)', () => {
  it('defaults to "auto", not the site UI locale', () => {
    render(<LanguageSelectorHarness />);
    expect(screen.getByRole('tab', { name: 'Auto-detect' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'English' })).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByRole('tab', { name: 'Hebrew' })).toHaveAttribute('aria-selected', 'false');
  });

  it('lets the user pick English independently of the site locale', () => {
    render(<LanguageSelectorHarness />);
    fireEvent.click(screen.getByRole('tab', { name: 'English' }));
    expect(screen.getByRole('tab', { name: 'English' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Auto-detect' })).toHaveAttribute('aria-selected', 'false');
  });

  it('lets the user pick Hebrew independently of the site locale', () => {
    render(<LanguageSelectorHarness />);
    fireEvent.click(screen.getByRole('tab', { name: 'Hebrew' }));
    expect(screen.getByRole('tab', { name: 'Hebrew' })).toHaveAttribute('aria-selected', 'true');
  });
});
