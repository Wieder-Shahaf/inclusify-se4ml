import React from 'react';
import { render } from '@testing-library/react';
import { axe } from 'jest-axe';
import HealthWarningBanner from '@/components/HealthWarningBanner';

/**
 * jest-axe is registered in jest.setup.ts, but until this file no test actually
 * asserted with it — the matcher was wired up and unused, which made any claim
 * of "accessibility testing" hollow. These run the real axe ruleset over the
 * components users see when something has gone wrong, which is exactly where
 * accessible markup tends to be dropped.
 */

jest.mock('next/link', () => {
  const MockLink = ({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) => (
    <a href={href} className={className}>{children}</a>
  );
  MockLink.displayName = 'MockLink';
  return MockLink;
});

jest.mock('framer-motion', () => ({
  motion: {
    div: ({ children, ...props }: { children?: React.ReactNode; [key: string]: unknown }) => <div {...props}>{children}</div>,
  },
  AnimatePresence: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
}));

describe('accessibility', () => {
  it('the error banner has no axe violations', async () => {
    const { container } = render(
      <HealthWarningBanner
        message="The analysis model is temporarily unavailable."
        variant="error"
        linkHref="/en/glossary"
        linkText="Browse the glossary"
      />
    );
    expect(await axe(container)).toHaveNoViolations();
  });

  it('the warning variant has no axe violations', async () => {
    const { container } = render(
      <HealthWarningBanner message="Results may be incomplete." variant="warning" />
    );
    expect(await axe(container)).toHaveNoViolations();
  });

  it('a right-to-left render has no axe violations', async () => {
    // Hebrew is a first-class locale; direction is set on the document in the
    // real app, so assert the banner is still clean inside an RTL subtree.
    const { container } = render(
      <div dir="rtl" lang="he">
        <HealthWarningBanner message="מודל הניתוח אינו זמין כרגע." variant="error" />
      </div>
    );
    expect(await axe(container)).toHaveNoViolations();
  });
});
