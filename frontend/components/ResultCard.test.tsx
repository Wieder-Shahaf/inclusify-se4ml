import { render, screen } from '@testing-library/react';
import ResultCard, { Result } from './ResultCard';

// Mock next-intl (pulled in via SeverityBadge)
jest.mock('next-intl', () => ({
  useTranslations: () => (key: string) => key,
}));

const base: Result = {
  phrase: 'sexual preference',
  severity: 'outdated',
  explanation: 'Outdated terminology.',
  suggestion: 'sexual orientation',
};

describe('ResultCard citations (AC-A3)', () => {
  it('renders the citation link when the provider supplied one', () => {
    render(
      <ResultCard
        r={{ ...base, references: [{ label: 'APA style guide', url: 'https://apa.example/guide' }] }}
      />
    );
    const link = screen.getByRole('link', { name: 'APA style guide' });
    expect(link).toHaveAttribute('href', 'https://apa.example/guide');
    expect(screen.queryByText(/Unverified/)).not.toBeInTheDocument();
  });

  it('marks the finding unverified when no citation was supplied', () => {
    render(<ResultCard r={base} />);
    expect(screen.getByText(/Unverified — no citation/)).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('renders a url-less citation as plain text, not a link', () => {
    render(<ResultCard r={{ ...base, references: [{ label: 'Internal guideline', url: '' }] }} />);
    expect(screen.getByText('Internal guideline')).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.queryByText(/Unverified/)).not.toBeInTheDocument();
  });
});
