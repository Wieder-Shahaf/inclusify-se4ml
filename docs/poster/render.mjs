import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join, resolve } from 'node:path';

// Reuse the project's existing Playwright installation.
const requireFromFrontend = createRequire(
  new URL('../../frontend/package.json', import.meta.url),
);
const { chromium } = requireFromFrontend('@playwright/test');

const posterDir = dirname(fileURLToPath(import.meta.url));
const htmlPath = join(posterDir, 'poster.html');
const pdfPath = join(resolve(posterDir, '..'), 'Inclusify-Poster-SE4ML.pdf');
const previewPath = join(posterDir, 'poster-preview.png');

const browser = await chromium.launch(
  process.platform === 'darwin'
    ? { args: ['--single-process', '--no-zygote'] }
    : {},
);

try {
  const context = await browser.newContext({
    viewport: { width: 2646, height: 3780 },
    deviceScaleFactor: 2,
    colorScheme: 'light',
  });
  const page = await context.newPage();

  await page.goto(pathToFileURL(htmlPath).href, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);

  await page.pdf({
    path: pdfPath,
    width: '700mm',
    height: '1000mm',
    printBackground: true,
    pageRanges: '1',
  });

  await page.screenshot({
    path: previewPath,
    type: 'png',
    fullPage: true,
    animations: 'disabled',
  });

  console.log(`PDF: ${pdfPath}`);
  console.log(`PNG: ${previewPath}`);

  await context.close();
} finally {
  await browser.close();
}
