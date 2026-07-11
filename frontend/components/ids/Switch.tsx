'use client';

import { useState } from 'react';

export interface SwitchProps {
  checked?: boolean;
  defaultChecked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  id?: string;
  'aria-label'?: string;
}

/**
 * Inclusify — Switch (ported from the design kit).
 * 36×20 track, white thumb, pride-purple when on, RTL-aware. Controlled
 * (`checked` + `onCheckedChange`) or uncontrolled (`defaultChecked`).
 */
export function Switch({
  checked,
  defaultChecked = false,
  onCheckedChange,
  disabled = false,
  id,
  'aria-label': ariaLabel,
}: SwitchProps) {
  const isControlled = checked !== undefined;
  const [internal, setInternal] = useState(defaultChecked);
  const on = isControlled ? checked : internal;

  const toggle = () => {
    if (disabled) return;
    const next = !on;
    if (!isControlled) setInternal(next);
    onCheckedChange?.(next);
  };

  return (
    <button
      type="button"
      role="switch"
      id={id}
      aria-checked={on}
      aria-label={ariaLabel}
      data-state={on ? 'checked' : 'unchecked'}
      className="ids-switch"
      disabled={disabled}
      onClick={toggle}
    >
      <span className="ids-switch__thumb" />
    </button>
  );
}
