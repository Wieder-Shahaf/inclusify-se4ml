import createNextIntlPlugin from 'next-intl/plugin';
import withBundleAnalyzer from '@next/bundle-analyzer';
import { fileURLToPath } from 'url';
import { dirname, resolve } from 'path';

const __dirname = dirname(fileURLToPath(import.meta.url));

const withNextIntl = createNextIntlPlugin('./i18n/request.ts');

const withAnalyzer = withBundleAnalyzer({
  enabled: process.env.ANALYZE === 'true',
});

// npm workspaces hoists these to the repo root — resolve them so both
// Turbopack (relative path from CWD) and webpack (absolute path) can find them.
const workspaceRoot = resolve(__dirname, '..');
const hoistedPackages = ['react-pdf', 'pdfjs-dist', 'docx-preview', 'react-markdown', 'remark-gfm'];

const turboAlias = Object.fromEntries(
  hoistedPackages.map((pkg) => [pkg, `../node_modules/${pkg}`])
);

const webpackAlias = Object.fromEntries(
  hoistedPackages.map((pkg) => [pkg, resolve(workspaceRoot, 'node_modules', pkg)])
);

// M3: lock down the HTML/JS the browser executes. The backend already sets
// some security headers, but only on API JSON responses — the app shell had
// none. The API origin needs both http(s) (fetch/upload) and ws(s) (admin
// live dashboards) in connect-src.
const apiUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const apiWsUrl = apiUrl.replace(/^http/, 'ws');

const csp = [
  "default-src 'self'",
  // unsafe-inline: Next App Router injects inline hydration scripts; nonce
  // plumbing is out of scope (ponytail: revisit if/when nonces land).
  // unsafe-eval + blob: dev only — Turbopack/Next dev server needs both.
  `script-src 'self' 'unsafe-inline' blob: https://unpkg.com${process.env.NODE_ENV === 'development' ? " 'unsafe-eval'" : ''}`,
  // react-pdf loads its pdf.worker from unpkg (see DocumentViewer workerSrc).
  "worker-src 'self' blob: https://unpkg.com",
  `connect-src 'self' ${apiUrl} ${apiWsUrl} https://unpkg.com`,
  `img-src 'self' data: blob: ${apiUrl}`,
  `media-src 'self' blob: ${apiUrl}`,
  "style-src 'self' 'unsafe-inline'",
  "font-src 'self' data:",
  "object-src 'none'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join('; ');

/** @type {import('next').NextConfig} */
const nextConfig = {
  turbopack: {
    resolveAlias: turboAlias,
  },
  output: 'standalone',
  async headers() {
    return [
      {
        source: '/(.*)',
        headers: [
          { key: 'Content-Security-Policy', value: csp },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
        ],
      },
    ];
  },
  webpack: (config) => {
    config.resolve.alias.canvas = false;
    Object.assign(config.resolve.alias, webpackAlias);
    return config;
  },
};

export default withAnalyzer(withNextIntl(nextConfig));
