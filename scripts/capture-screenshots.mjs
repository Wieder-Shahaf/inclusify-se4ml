/**
 * Capture the README feature screenshots against a running local stack.
 *
 * Reuses the Playwright install that already lives in frontend/ — this adds no
 * dependency. Auth is injected as a pre-minted bearer token in localStorage
 * (the app reads `auth_token` there) so the capture needs no password and no
 * interactive login.
 *
 *   docker compose --profile dev up          # stack must be running
 *   TOKEN_FILE=/path/to/token node scripts/capture-screenshots.mjs
 *
 * Viewport is 1440x900 at deviceScaleFactor 2, producing 2880x1800 PNGs that
 * match the dimensions of the pre-existing analysis screenshots.
 */
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import { readFile, mkdir, stat } from 'node:fs/promises';

const requireFromFrontend = createRequire(
  new URL('../frontend/package.json', import.meta.url),
);
const { chromium } = requireFromFrontend('@playwright/test');

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const outDir = join(repoRoot, 'docs', 'screenshots');
const BASE = process.env.APP_URL || 'http://localhost';
const tokenFile = process.env.TOKEN_FILE;

if (!tokenFile) {
  console.error('TOKEN_FILE is required (path to a file containing the bearer token).');
  process.exit(1);
}
const token = (await readFile(tokenFile, 'utf8')).trim();
await mkdir(outDir, { recursive: true });

/**
 * Next.js renders a dev-mode indicator badge into a <nextjs-portal> element.
 * It is not part of the product and must not appear in documentation images.
 */
const HIDE_DEV_CHROME = `
  nextjs-portal, [data-nextjs-toast], #__next-build-watcher { display: none !important; }
`;

/** Pages to capture. `after` runs extra interaction before the shot. */
const TARGETS = [
  {
    name: 'forum.png',
    path: '/en/forum',
    wait: 'text=Preferred phrasing for gender',
  },
  {
    name: 'forum-post.png',
    path: '/en/forum/aaaa0002-0000-4000-8000-000000000002',
    wait: 'text=presupposes a choice',
  },
  {
    name: 'forum-messages.png',
    path: '/en/forum/messages',
    wait: 'text=Maya Cohen',
  },
  {
    name: 'dashboard.png',
    path: '/en/dashboard',
  },

  },
  // Grafana itself, not the admin tab that links to it. The tab is a launcher
  // with two cards; the dashboards are the actual evidence for the queue and
  // scaling claims. Anonymous viewer access is enabled locally, so no login.
  {
    name: 'grafana-traffic.png',
    path: '/grafana/d/inclusify-main?from=now-15m&to=now&kiosk',
    wait: 'text=Requests',
    settle: 6000,
  },
  // NOT captured: the Logs dashboard. The backend logs WebSocket ticket JWTs
  // inline ("WebSocket /api/v1/admin/ws?ticket=eyJhbGci..."), so any log view
  // puts a credential in the image. Filtering by service does not help --
  // the app's own logs carry them.

];

const browser = await chromium.launch({ executablePath: chromium.executablePath() });
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  deviceScaleFactor: 2,
  colorScheme: 'light',
  locale: 'en-US',
});

// Seed auth before any page script runs, for every document in the context.
await context.addInitScript(([tok]) => {
  const expiry = new Date(Date.now() + 60 * 60 * 1000).toISOString();
  localStorage.setItem('auth_token', tok);
  localStorage.setItem('auth_token_expiry', expiry);
}, [token]);

const page = await context.newPage();
const results = [];

for (const target of TARGETS) {
  const url = `${BASE}${target.path}`;
  try {
    await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 });
    await page.addStyleTag({ content: HIDE_DEV_CHROME });
    if (target.wait) {
      await page.waitForSelector(target.wait, { timeout: 20000 });
    }
    // Let Framer Motion entrance animations (and Grafana panel queries) settle.
    await page.waitForTimeout(target.settle ?? 1500);
    if (target.after) await target.after(page);

    const out = join(outDir, target.name);
    await page.screenshot({ path: out, animations: 'disabled' });
    const { size } = await stat(out);
    results.push(`  OK    ${target.name.padEnd(26)} ${(size / 1024).toFixed(0)} KB  <- ${target.path}`);
  } catch (err) {
    results.push(`  FAIL  ${target.name.padEnd(26)} ${String(err).split('\n')[0].slice(0, 90)}`);
  }
}

await browser.close();
console.log(results.join('\n'));
