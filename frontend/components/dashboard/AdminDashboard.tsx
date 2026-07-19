'use client';

import { useState, Suspense } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import { BarChart3 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { SegmentedControl } from '@/components/ids';
import ModelPerformanceTab from './ModelPerformanceTab';
import OverviewTab from './OverviewTab';
import UsersTab from './UsersTab';
import FeedbackTab from './FeedbackTab';
import ObservabilityTab, { type ObservabilityTranslations } from './ObservabilityTab';

interface AdminDashboardProps {
  translations: {
    title: string;
    subtitle: string;
    tabs: {
      overview: string;
      users: string;
      modelPerformance: string;
      feedback: string;
      observability: string;
    };
    modelMetrics: {
      kpis: {
        avgLatency: string;
        errorRate: string;
        fallbackRate: string;
        totalLlmCalls: string;
      };
      modeBreakdown: {
        title: string;
        llm: string;
        analyses: string;
      };
      noData: string;
    };
    timeRanges: {
      week: string;
      month: string;
      quarter: string;
      year: string;
    };
    kpis: {
      totalAnalyses: string;
      activeUsers: string;
      totalUsers: string;
      findingsFound: string;
    };
    sections: {
      recentActivity: string;
      recentActivityDesc: string;
    };
    activity: {
      found: string;
      issues: string;
    };
    users: {
      searchPlaceholder: string;
      noResults: string;
    };
    feedback: {
      title: string;
      filterAll: string;
      filterUp: string;
      filterDown: string;
      colVote: string;
      colFlaggedText: string;
      colSeverity: string;
      colUser: string;
      colDate: string;
      colComment: string;
      noData: string;
      helpful: string;
      falsePositive: string;
      anonymous: string;
    };
    observability: ObservabilityTranslations & { title: string };
  };
}

type TabKey = 'overview' | 'users' | 'model-performance' | 'feedback' | 'observability';

// Skeleton loader for suspense fallback
function DashboardSkeleton() {
  return (
    <div className="mx-auto flex w-full max-w-7xl flex-1 min-h-0 flex-col gap-3 py-3 animate-pulse">
      <div className="flex shrink-0 items-center justify-between">
        <div>
          <div className="h-7 w-48 bg-slate-200 dark:bg-slate-700 rounded mb-2" />
          <div className="h-4 w-64 bg-slate-200 dark:bg-slate-700 rounded" />
        </div>
        <div className="h-10 w-32 bg-slate-200 dark:bg-slate-700 rounded" />
      </div>
      <div className="h-11 w-full bg-slate-200 dark:bg-slate-700 rounded" />
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-16 bg-slate-200 dark:bg-slate-700 rounded-xl" />
        ))}
      </div>
    </div>
  );
}

function AdminDashboardContent({ translations }: AdminDashboardProps) {
  const searchParams = useSearchParams();
  const router = useRouter();

  const activeTab = (searchParams.get('tab') as TabKey) || 'overview';
  const [days, setDays] = useState<number>(30);

  const setActiveTab = (tab: TabKey) => {
    const params = new URLSearchParams(searchParams);
    params.set('tab', tab);
    router.push(`?${params.toString()}`);
  };

  const tabs: { key: TabKey; label: string }[] = [
    { key: 'overview', label: translations.tabs.overview },
    { key: 'users', label: translations.tabs.users },
    { key: 'model-performance', label: translations.tabs.modelPerformance },
    { key: 'feedback', label: translations.tabs.feedback },
    { key: 'observability', label: translations.tabs.observability },
  ];

  const timeRangeOptions = [
    { value: 7, label: translations.timeRanges.week },
    { value: 30, label: translations.timeRanges.month },
    { value: 90, label: translations.timeRanges.quarter },
    { value: 365, label: translations.timeRanges.year },
  ];

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-1 min-h-0 flex-col gap-3 overflow-hidden py-3">
      {/* Header with time range selector */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-800 dark:text-white flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-pride-purple" />
            {translations.title}
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            {translations.subtitle}
          </p>
        </div>
        <SegmentedControl
          size="sm"
          ariaLabel="Time range"
          value={String(days)}
          onChange={(v) => setDays(Number(v))}
          options={timeRangeOptions.map((opt) => ({ value: String(opt.value), label: opt.label }))}
        />
      </div>

      {/* Tab Navigation */}
      <div className="grid h-11 shrink-0 grid-cols-5 border-b border-slate-200 dark:border-slate-700">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={cn(
              'h-11 min-w-0 px-2 text-center text-sm font-medium border-b-2 -mb-px transition-colors',
              activeTab === tab.key
                ? 'border-pride-purple text-pride-purple'
                : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'
            )}
          >
            <span className="block truncate">{tab.label}</span>
          </button>
        ))}
      </div>

      {/* Tab Content */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {activeTab === 'overview' && (
          <OverviewTab
            days={days}
            translations={{
              kpis: translations.kpis,
              sections: translations.sections,
              activity: translations.activity,
            }}
          />
        )}
        {activeTab === 'users' && (
          <UsersTab translations={{ users: translations.users }} />
        )}
        {activeTab === 'model-performance' && (
          <ModelPerformanceTab
            days={days}
            translations={translations.modelMetrics}
          />
        )}
        {activeTab === 'feedback' && (
          <FeedbackTab translations={translations.feedback} />
        )}
        {activeTab === 'observability' && (
          <ObservabilityTab translations={translations.observability} />
        )}
      </div>
    </div>
  );
}

// Wrap with Suspense for useSearchParams (required in Next.js 14+)
export default function AdminDashboard({ translations }: AdminDashboardProps) {
  return (
    <Suspense fallback={<DashboardSkeleton />}>
      <AdminDashboardContent translations={translations} />
    </Suspense>
  );
}
