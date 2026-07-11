'use client';

import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react';

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: ReactNode;
  error?: ReactNode;
  /** Optional node rendered on the trailing side of the label row (e.g. a "Forgot password?" link). */
  labelAccessory?: ReactNode;
}

/**
 * Ref-forwarding text field built on the shared .ids-field / .ids-input styles.
 * The ids `Input` primitive isn't ref-forwarding, so react-hook-form's
 * `register()` (which supplies a ref) can't be spread onto it — this can.
 */
export const TextField = forwardRef<HTMLInputElement, TextFieldProps>(function TextField(
  { label, error, labelAccessory, id, className = '', ...rest },
  ref,
) {
  return (
    <div className="ids-field">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <label className="ids-field__label" htmlFor={id}>
          {label}
        </label>
        {labelAccessory}
      </div>
      <div className="ids-input-wrap">
        <input
          id={id}
          ref={ref}
          className={['ids-input', error ? 'ids-input--error' : '', className].filter(Boolean).join(' ')}
          aria-invalid={!!error}
          {...rest}
        />
      </div>
      {error && <span className="ids-field__msg ids-field__msg--error">{error}</span>}
    </div>
  );
});
