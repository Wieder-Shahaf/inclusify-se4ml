import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import MultiFileUpload from './MultiFileUpload';

jest.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({ user: { id: 'user-123' } }),
}));

const mockUploadBatch = jest.fn();
jest.mock('@/lib/api/client', () => ({
  uploadBatch: (...args: unknown[]) => mockUploadBatch(...args),
}));

const mockMutate = jest.fn();
jest.mock('swr', () => ({
  mutate: (...args: unknown[]) => mockMutate(...args),
}));

function makeFile(name: string, type: string, size = 1024): File {
  const file = new File(['x'], name, { type });
  // Avoid actually allocating `size` bytes of content for the large-file
  // test — File.size is read-only, so override it directly instead.
  Object.defineProperty(file, 'size', { value: size });
  return file;
}

/**
 * #51 QA sweep: the dashboard had zero UI for the working backend
 * POST /upload/batch (N files -> N queued jobs, +urgent). This exercises the
 * new dropzone/urgent-toggle/submit flow end to end against a mocked
 * uploadBatch, and the client-side file-type/size validation that avoids the
 * backend's all-or-nothing batch failure on an obviously bad file.
 */
describe('MultiFileUpload (dashboard multi-upload, #51)', () => {
  beforeEach(() => {
    mockUploadBatch.mockReset();
    mockMutate.mockReset();
  });

  function getFileInput(): HTMLInputElement {
    return document.querySelector('input[type="file"]') as HTMLInputElement;
  }

  it('adds a valid file to the list and enables submit', () => {
    render(<MultiFileUpload locale="en" />);
    fireEvent.change(getFileInput(), { target: { files: [makeFile('doc.pdf', 'application/pdf')] } });

    expect(screen.getByText('doc.pdf')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Upload 1 file to queue/ })).not.toBeDisabled();
  });

  it('rejects an unsupported file type without adding it to the list', () => {
    render(<MultiFileUpload locale="en" />);
    fireEvent.change(getFileInput(), { target: { files: [makeFile('virus.exe', 'application/x-msdownload')] } });

    expect(screen.queryByText('virus.exe')).not.toBeInTheDocument();
    expect(screen.getByText(/Only PDF, DOCX, PPTX, or TXT files are supported/)).toBeInTheDocument();
  });

  it('rejects a file over 50MB', () => {
    render(<MultiFileUpload locale="en" />);
    const big = makeFile('big.pdf', 'application/pdf', 51 * 1024 * 1024);
    fireEvent.change(getFileInput(), { target: { files: [big] } });

    expect(screen.queryByText('big.pdf')).not.toBeInTheDocument();
    expect(screen.getByText(/Each file must be under 50MB/)).toBeInTheDocument();
  });

  it('removes a file from the list before submitting', () => {
    render(<MultiFileUpload locale="en" />);
    fireEvent.change(getFileInput(), { target: { files: [makeFile('doc.pdf', 'application/pdf')] } });
    expect(screen.getByText('doc.pdf')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Remove doc.pdf/ }));
    expect(screen.queryByText('doc.pdf')).not.toBeInTheDocument();
  });

  it('submits the batch with the authenticated user id and urgent flag, then revalidates documents', async () => {
    mockUploadBatch.mockResolvedValue({ count: 1, jobs: [] });
    render(<MultiFileUpload locale="en" />);

    fireEvent.change(getFileInput(), { target: { files: [makeFile('doc.txt', 'text/plain')] } });
    fireEvent.click(screen.getByLabelText(/Mark this batch as urgent/));
    fireEvent.click(screen.getByRole('button', { name: /Upload 1 file to queue/ }));

    await waitFor(() => expect(mockUploadBatch).toHaveBeenCalledTimes(1));
    expect(mockUploadBatch).toHaveBeenCalledWith(
      [expect.objectContaining({ name: 'doc.txt' })],
      { clientId: 'user-123', urgent: true },
    );
    await waitFor(() => expect(mockMutate).toHaveBeenCalledWith('my-documents'));
    // File list clears after a successful submit
    await waitFor(() => expect(screen.queryByText('doc.txt')).not.toBeInTheDocument());
  });

  it('shows an error message when the batch upload fails', async () => {
    mockUploadBatch.mockRejectedValue(new Error('Batch upload failed: 400 - Unsupported file format: bad.pdf'));
    render(<MultiFileUpload locale="en" />);

    fireEvent.change(getFileInput(), { target: { files: [makeFile('doc.pdf', 'application/pdf')] } });
    fireEvent.click(screen.getByRole('button', { name: /Upload 1 file to queue/ }));

    await waitFor(() =>
      expect(screen.getByText(/Batch upload failed: 400/)).toBeInTheDocument()
    );
  });

  it('renders Hebrew labels for locale="he"', () => {
    render(<MultiFileUpload locale="he" />);
    expect(screen.getByText('העלאת מספר מסמכים לתור')).toBeInTheDocument();
  });
});
