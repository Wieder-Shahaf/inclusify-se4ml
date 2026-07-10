import Link from 'next/link';
import './globals.css';

export default function RootNotFound() {
  return (
    <html lang="en">
      <body className="flex min-h-dvh flex-col items-center justify-center gap-4 text-center">
        <h1 className="text-4xl font-bold">404</h1>
        <p className="text-muted-foreground">The page you were looking for could not be found.</p>
        <Link href="/" className="text-primary underline">
          Back to home
        </Link>
      </body>
    </html>
  );
}
