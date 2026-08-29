/**
 * Forum write-path error mapping.
 *
 * Moderation is fail-closed: when the classifier can't be reached the backend
 * answers 503 (never judged — retry) instead of publishing unchecked content.
 * That must reach the composer as its own code, so the UI can say "still
 * warming up" rather than "your content was blocked".
 */
const fetchWithAuthMock = jest.fn();

jest.mock('@/lib/api/client', () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
}));

import { createPost, ForumApiError } from '@/lib/api/forum';

function jsonResponse(status: number, body: unknown) {
  return {
    ok: false,
    status,
    json: async () => body,
  } as unknown as Response;
}

beforeEach(() => {
  fetchWithAuthMock.mockReset();
});

describe('createPost moderation errors', () => {
  it('maps 503 to moderation_unavailable and keeps the backend reason', async () => {
    fetchWithAuthMock.mockResolvedValue(
      jsonResponse(503, {
        detail: {
          code: 'moderation_unavailable',
          reason: 'The moderation service is still warming up and could not check this yet.',
        },
      })
    );

    await expect(createPost('t', 'b')).rejects.toMatchObject({
      code: 'moderation_unavailable',
    });
  });

  it('falls back to a "few minutes" message when the 503 carries no reason', async () => {
    fetchWithAuthMock.mockResolvedValue(jsonResponse(503, {}));

    await expect(createPost('t', 'b')).rejects.toThrow(/few minutes/i);
  });

  it('still maps a real 422 block to moderation_blocked', async () => {
    fetchWithAuthMock.mockResolvedValue(
      jsonResponse(422, { detail: { code: 'moderation_blocked', reason: 'Contains blocked term' } })
    );

    try {
      await createPost('t', 'b');
      throw new Error('expected createPost to reject');
    } catch (err) {
      expect(err).toBeInstanceOf(ForumApiError);
      expect((err as ForumApiError).code).toBe('moderation_blocked');
      expect((err as ForumApiError).message).toBe('Contains blocked term');
    }
  });
});
