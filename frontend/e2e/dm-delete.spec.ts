import { test, expect, type Page } from '@playwright/test';

// End-to-end check of the WhatsApp-style delete dialog against the live stack.
// Seeds conversations via the API so the logged-in user has one thread the
// counterpart HASN'T seen (both delete options offered) and one they HAVE
// (only "delete for me"), then drives the browser UI.

// Default to the nginx edge, which is the single published entry point of the
// Compose stack (CONTRACT-TOPO): the backend has no published port, so the old
// localhost:8000 default made this spec fail at the first fetch on a stack
// brought up exactly as the README documents.
const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost';
const APP = process.env.APP_URL || 'http://localhost';
const PW = 'Passw0rd!123';

async function register(email: string) {
  await fetch(`${API}/auth/jwt/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password: PW }),
  });
  const res = await fetch(`${API}/auth/jwt/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ username: email, password: PW }),
  });
  const { access_token } = await res.json();
  const me = await (await fetch(`${API}/users/me`, { headers: { Authorization: `Bearer ${access_token}` } })).json();
  return { token: access_token as string, id: me.id as string };
}

async function sendDm(token: string, toId: string, body: string) {
  await fetch(`${API}/api/v1/forum/dm/${toId}`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ body }),
  });
}

async function markRead(token: string, otherId: string) {
  await fetch(`${API}/api/v1/forum/dm/${otherId}/read`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
  });
}

async function seedSession(page: Page, token: string) {
  const expiry = new Date(Date.now() + 30 * 864e5).toISOString();
  await page.addInitScript(
    ([t, e]) => {
      localStorage.setItem('auth_token', t);
      localStorage.setItem('auth_token_expiry', e);
    },
    [token, expiry],
  );
}

test('delete dialog gates "for everyone" on whether the other side has seen it', async ({ page }) => {
  const sfx = Date.now();
  const A = await register(`e2e_a_${sfx}@example.com`);          // the logged-in user
  const seen = await register(`e2e_seen_${sfx}@example.com`);     // will read A's msg
  const unseen = await register(`e2e_unseen_${sfx}@example.com`); // will NOT read

  await sendDm(A.token, seen.id, 'A to seen-user');
  await markRead(seen.token, A.id);            // counterpart reads → other_seen = true
  await sendDm(A.token, unseen.id, 'A to unseen-user'); // stays unseen

  await seedSession(page, A.token);
  await page.goto(`${APP}/en/forum/messages`);

  // Both conversation rows render.
  const rows = page.locator('.group.relative');
  await expect(rows).toHaveCount(2, { timeout: 15000 });

  // Row for the UNSEEN counterpart → both delete options.
  const unseenRow = page.locator('.group.relative', { hasText: 'e2e_unseen' });
  await unseenRow.getByRole('button', { name: 'Delete conversation' }).click({ force: true });
  await expect(page.getByRole('button', { name: 'Delete for everyone' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Delete for me' })).toBeVisible();
  await page.getByRole('button', { name: 'Cancel' }).click();

  // Row for the SEEN counterpart → only "delete for me".
  const seenRow = page.locator('.group.relative', { hasText: 'e2e_seen' });
  await seenRow.getByRole('button', { name: 'Delete conversation' }).click({ force: true });
  await expect(page.getByRole('button', { name: 'Delete for me' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Delete for everyone' })).toHaveCount(0);

  // Delete-for-me removes the row.
  await page.getByRole('button', { name: 'Delete for me' }).click();
  await expect(page.locator('.group.relative', { hasText: 'e2e_seen' })).toHaveCount(0, { timeout: 10000 });
});
