import Link from 'next/link';
import { getLocale } from 'next-intl/server';

export default async function LocaleNotFound() {
  const locale = await getLocale();
  const isHebrew = locale === 'he';

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 py-24 text-center">
      <h1 className="text-4xl font-bold">404</h1>
      <p className="text-muted-foreground">
        {isHebrew ? 'הדף שחיפשת לא נמצא.' : 'The page you were looking for could not be found.'}
      </p>
      <Link href="/" className="text-primary underline">
        {isHebrew ? 'חזרה לדף הבית' : 'Back to home'}
      </Link>
    </div>
  );
}
