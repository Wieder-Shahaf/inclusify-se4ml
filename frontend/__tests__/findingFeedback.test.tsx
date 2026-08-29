/**
 * Per-finding feedback on stored runs (My Analyses).
 *
 * These votes are what make the admin Feedback tab non-empty, so the payload
 * has to survive the backend's constraints: flagged_text is capped at 500
 * chars server-side and submitFeedback swallows errors, so an over-long
 * excerpt would silently vanish rather than 422 visibly.
 */
import { render, screen, fireEvent } from '@testing-library/react';

const submitFeedbackMock = jest.fn();

jest.mock('@/lib/api/client', () => ({
  submitFeedback: (...args: unknown[]) => submitFeedbackMock(...args),
}));

import { FindingFeedback } from '@/components/FindingFeedback';

const finding = {
  finding_id: 'f-1',
  category: 'Medicalization',
  severity: 'high' as const,
  start_idx: 10,
  end_idx: 25,
  confidence: 0.9,
  explanation: null,
  excerpt: 'homosexual lifestyle',
  suggestion: null,
  citation: null,
};

function renderIt(overrides: Partial<Parameters<typeof FindingFeedback>[0]> = {}) {
  const onVote = jest.fn();
  const utils = render(
    <FindingFeedback
      finding={finding}
      runId="run-1"
      vote={undefined}
      onVote={onVote}
      isHe={false}
      {...overrides}
    />
  );
  return { onVote, ...utils };
}

beforeEach(() => {
  submitFeedbackMock.mockReset();
});

it('sends an up vote carrying the run and finding ids', () => {
  const { onVote } = renderIt();

  fireEvent.click(screen.getByRole('button', { name: 'Yes' }));

  expect(onVote).toHaveBeenCalledWith('f-1', 'up');
  expect(submitFeedbackMock).toHaveBeenCalledWith({
    vote: 'up',
    flaggedText: 'homosexual lifestyle',
    severity: 'high',
    startIdx: 10,
    endIdx: 25,
    findingId: 'f-1',
    runId: 'run-1',
  });
});

it('sends a down vote', () => {
  renderIt();
  fireEvent.click(screen.getByRole('button', { name: 'No' }));
  expect(submitFeedbackMock).toHaveBeenCalledWith(
    expect.objectContaining({ vote: 'down', findingId: 'f-1' })
  );
});

it('truncates an over-long excerpt to the 500-char server cap', () => {
  renderIt({ finding: { ...finding, excerpt: 'x'.repeat(900) } });

  fireEvent.click(screen.getByRole('button', { name: 'Yes' }));

  const payload = submitFeedbackMock.mock.calls[0][0];
  expect(payload.flaggedText).toHaveLength(500);
});

it('tolerates a finding with no excerpt', () => {
  renderIt({ finding: { ...finding, excerpt: null } });
  fireEvent.click(screen.getByRole('button', { name: 'Yes' }));
  expect(submitFeedbackMock.mock.calls[0][0].flaggedText).toBe('');
});

it('marks the cast vote as pressed so a re-opened analysis shows it', () => {
  renderIt({ vote: 'up' });

  expect(screen.getByRole('button', { name: 'Yes' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('button', { name: 'No' })).toHaveAttribute('aria-pressed', 'false');
  expect(screen.getByText(/change your rating/i)).toBeInTheDocument();
});

it('does not re-send the vote already held — no duplicate row, no wasted write', () => {
  const { onVote } = renderIt({ vote: 'up' });

  fireEvent.click(screen.getByRole('button', { name: 'Yes' }));

  expect(submitFeedbackMock).not.toHaveBeenCalled();
  expect(onVote).not.toHaveBeenCalled();
});

it('lets a user switch their vote, correcting a misclick', () => {
  const { onVote } = renderIt({ vote: 'up' });

  fireEvent.click(screen.getByRole('button', { name: 'No' }));

  // The backend upserts on (finding_id, user_id), so this REPLACES the
  // previous vote rather than adding a second one.
  expect(onVote).toHaveBeenCalledWith('f-1', 'down');
  expect(submitFeedbackMock).toHaveBeenCalledWith(
    expect.objectContaining({ vote: 'down', findingId: 'f-1', runId: 'run-1' })
  );
});

it('renders Hebrew copy in the he locale', () => {
  renderIt({ isHe: true });
  expect(screen.getByRole('button', { name: 'כן' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'לא' })).toBeInTheDocument();
});
