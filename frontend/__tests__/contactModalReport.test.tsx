/**
 * "Request further review" from My Analyses attaches the stored run's report.
 *
 * ContactModal can render a report itself from an `analysis` object, but that
 * path does not pass filteredResults / displayScore / displayCounts — which a
 * STORED run needs, because its score and findings are the persisted ones. So
 * My Analyses renders the PDF with the same call its Download button uses and
 * hands the finished blob over. If ContactModal ever re-rendered it instead,
 * the reviewer would receive a report whose numbers disagree with the one the
 * user downloaded from the same row.
 */
import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';

const mockExportReport = jest.fn();
jest.mock('@/lib/exportReport', () => ({
  exportReport: (...a: unknown[]) => mockExportReport(...a),
}));

const mockSend = jest.fn().mockResolvedValue(undefined);
jest.mock('@/lib/api/contact', () => ({
  sendContactMessage: (params: unknown) => mockSend(params),
}));

jest.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { full_name: 'A Tester', email: 'a@test', institution: 'Technion', id: 'u1', role: 'user' },
  }),
}));

jest.mock('next-intl', () => ({ useTranslations: () => (k: string) => k }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

import ContactModal from '@/components/ContactModal';

const REPORT = new Blob(['%PDF-1.4 stored'], { type: 'application/pdf' });

function open(props: Record<string, unknown> = {}) {
  return render(<ContactModal open onClose={() => {}} {...props} />);
}

async function submit() {
  // Both fields are required (zod min(1)), so fill them by their registered
  // names rather than by role — subject and message are both textboxes.
  const subject = document.querySelector('input[name="subject"]') as HTMLInputElement;
  const message = document.querySelector('textarea[name="message"]') as HTMLTextAreaElement;
  fireEvent.change(subject, { target: { value: 'Further review' } });
  fireEvent.change(message, { target: { value: 'please look' } });
  fireEvent.submit(document.querySelector('form') as HTMLFormElement);
}

describe('ContactModal report attachment', () => {
  beforeEach(() => {
    mockExportReport.mockClear();
    mockSend.mockClear();
  });

  it('sends the supplied report as-is and never re-renders one', async () => {
    open({ reportBlob: REPORT, defaultSubject: 'Further review', defaultMessage: 'please look' });
    await submit();

    await waitFor(() => expect(mockSend).toHaveBeenCalled());
    expect(mockSend.mock.calls[0][0].pdfBlob).toBe(REPORT);
    // The whole point: a stored run's PDF is already correct, so rendering a
    // second one here would be both wasteful and wrong.
    expect(mockExportReport).not.toHaveBeenCalled();
  });

  it('prefills the subject and message the caller passed', () => {
    open({ reportBlob: REPORT, defaultSubject: 'Further review: paper.pdf', defaultMessage: 'please look' });
    expect(screen.getByDisplayValue('Further review: paper.pdf')).toBeInTheDocument();
    expect(screen.getByDisplayValue('please look')).toBeInTheDocument();
  });

  it('still sends with no report at all — the plain contact form', async () => {
    open();
    await submit();

    await waitFor(() => expect(mockSend).toHaveBeenCalled());
    expect(mockSend.mock.calls[0][0].pdfBlob).toBeUndefined();
    expect(mockExportReport).not.toHaveBeenCalled();
  });
});
