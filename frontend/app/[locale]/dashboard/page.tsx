import { redirect } from 'next/navigation';

// The design folds "My Documents" into the merged "My Analyses" screen.
// /dashboard now redirects there to avoid a duplicate list.
export default async function DashboardPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  redirect(`/${locale}/history`);
}
