'use client';

import { BarChart3, ScrollText, ExternalLink, LayoutGrid } from 'lucide-react';
import { Button } from '@/components/ids';

// Grafana lives behind the edge at /grafana. Locally the app is also exposed on
// the dev port :3000, where a bare "/grafana" would hit Next.js, not the edge —
// so compose sets NEXT_PUBLIC_GRAFANA_URL to the absolute edge URL
// (http://localhost/grafana). On Azure it's unset and the relative default
// works (same origin via caddy→nginx, no separate dev port).
const GRAFANA_BASE = process.env.NEXT_PUBLIC_GRAFANA_URL || '/grafana';

export interface ObservabilityTranslations {
  subtitle: string;
  main: { title: string; desc: string; open: string };
  logs: { title: string; desc: string; open: string };
  allDashboards: string;
}

interface Props {
  translations: ObservabilityTranslations;
}

export default function ObservabilityTab({ translations: t }: Props) {
  const cards = [
    {
      key: 'main',
      href: `${GRAFANA_BASE}/d/inclusify-main`,
      icon: <BarChart3 className="h-6 w-6 text-pride-purple" />,
      title: t.main.title,
      desc: t.main.desc,
      open: t.main.open,
    },
    {
      key: 'logs',
      href: `${GRAFANA_BASE}/d/inclusify-logs`,
      icon: <ScrollText className="h-6 w-6 text-teal-500" />,
      title: t.logs.title,
      desc: t.logs.desc,
      open: t.logs.open,
    },
  ];

  return (
    <div className="h-full overflow-y-auto py-1">
      <p className="mb-4 text-sm text-slate-500 dark:text-slate-400">{t.subtitle}</p>

      <div className="grid gap-4 sm:grid-cols-2">
        {cards.map((c) => (
          <div
            key={c.key}
            className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-900"
          >
            <div>
              <div className="mb-3 inline-flex rounded-lg bg-slate-100 p-2.5 dark:bg-slate-800">
                {c.icon}
              </div>
              <h3 className="text-base font-semibold text-slate-800 dark:text-white">{c.title}</h3>
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{c.desc}</p>
            </div>
            <div className="mt-4">
              <Button
                href={c.href}
                target="_blank"
                rel="noopener noreferrer"
                variant="secondary"
                size="sm"
                trailingIcon={<ExternalLink className="h-4 w-4" />}
              >
                {c.open}
              </Button>
            </div>
          </div>
        ))}
      </div>

      <a
        href={GRAFANA_BASE}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-4 inline-flex items-center gap-1.5 text-sm text-pride-purple hover:underline"
      >
        <LayoutGrid className="h-4 w-4" />
        {t.allDashboards}
      </a>
    </div>
  );
}
