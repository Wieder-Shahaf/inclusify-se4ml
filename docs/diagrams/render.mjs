import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import { readFile, stat } from 'node:fs/promises';

// Reuse the project's existing Playwright installation.
const requireFromFrontend = createRequire(
  new URL('../../frontend/package.json', import.meta.url),
);
const { chromium } = requireFromFrontend('@playwright/test');

const diagramDir = dirname(fileURLToPath(import.meta.url));
const htmlPath = join(diagramDir, 'architecture.html');
const outputPath = join(resolve(diagramDir, '..'), 'architecture.png');

function pngDimensions(buffer) {
  if (buffer.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a') {
    throw new Error('Rendered output is not a PNG');
  }

  return {
    width: buffer.readUInt32BE(16),
    height: buffer.readUInt32BE(20),
  };
}

const browser = await chromium.launch(
  process.platform === 'darwin'
    ? { args: ['--single-process', '--no-zygote'] }
    : {},
);

try {
  const context = await browser.newContext({
    viewport: { width: 1600, height: 1260 },
    deviceScaleFactor: 2,
    colorScheme: 'light',
  });
  const page = await context.newPage();

  await page.goto(pathToFileURL(htmlPath).href, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({
    path: outputPath,
    type: 'png',
    fullPage: true,
    animations: 'disabled',
  });

  const buffer = await readFile(outputPath);
  const { width, height } = pngDimensions(buffer);
  const { size } = await stat(outputPath);
  console.log(`architecture.png: ${width}×${height}px · ${size} bytes`);

  await context.close();
} finally {
  await browser.close();
}
