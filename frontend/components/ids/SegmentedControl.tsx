'use client';

import { useState, type ReactNode } from 'react';

export type SegmentedOption =
  | string
  | { value: string; label?: ReactNode; icon?: ReactNode };

export interface SegmentedControlProps {
  options: SegmentedOption[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  size?: 'sm' | 'md';
  block?: boolean;
  ariaLabel?: string;
  className?: string;
}

/**
 * Inclusify — SegmentedControl (ported from the design kit).
 * Pill tab-switcher: analysis-language, upload/paste mode, glossary filters.
 * Works controlled (`value` + `onChange`) or uncontrolled (`defaultValue`).
 */
export function SegmentedControl({
  options = [],
  value,
  defaultValue,
  onChange,
  size = 'md',
  block = false,
  ariaLabel,
  className = '',
}: SegmentedControlProps) {
  const first = options[0];
  const firstValue =
    typeof first === 'object' && first !== null ? first.value : (first as string | undefined);
  const isControlled = value !== undefined;
  const [internal, setInternal] = useState<string | undefined>(defaultValue ?? firstValue);
  const current = isControlled ? value : internal;

  const select = (v: string) => {
    if (!isControlled) setInternal(v);
    onChange?.(v);
  };

  const cls = ['ids-seg', `ids-seg--${size}`, block ? 'ids-seg--block' : '', className]
    .filter(Boolean)
    .join(' ');

  return (
    <div role="tablist" aria-label={ariaLabel} className={cls}>
      {options.map((opt) => {
        const val = typeof opt === 'object' ? opt.value : opt;
        const label = typeof opt === 'object' ? (opt.label ?? opt.value) : opt;
        const icon = typeof opt === 'object' ? opt.icon : undefined;
        return (
          <button
            key={val}
            type="button"
            role="tab"
            aria-selected={current === val}
            className="ids-seg__btn"
            onClick={() => select(val)}
          >
            {icon}
            {label}
          </button>
        );
      })}
    </div>
  );
}
