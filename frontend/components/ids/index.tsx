/**
 * Inclusify Design System — primitive components (ported from the approved
 * design kit). Styling lives in app/design-system.css (.ids-* classes driven
 * by the token layer). These are thin, presentational wrappers; stateful
 * primitives (SegmentedControl, Switch) are separate 'use client' modules.
 */
import type {
  ReactNode,
  CSSProperties,
  ButtonHTMLAttributes,
  AnchorHTMLAttributes,
  InputHTMLAttributes,
  TextareaHTMLAttributes,
  HTMLAttributes,
} from 'react';

export { SegmentedControl } from './SegmentedControl';
export type { SegmentedControlProps, SegmentedOption } from './SegmentedControl';
export { Switch } from './Switch';
export type { SwitchProps } from './Switch';

/* ---- Button ------------------------------------------------------------ */
export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'on-brand';
export type ButtonSize = 'sm' | 'md' | 'lg';

interface ButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'type'>,
    Pick<AnchorHTMLAttributes<HTMLAnchorElement>, 'target' | 'rel'> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  block?: boolean;
  href?: string;
  type?: 'button' | 'submit' | 'reset';
  leadingIcon?: ReactNode;
  trailingIcon?: ReactNode;
}

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  block = false,
  disabled = false,
  href,
  type = 'button',
  className = '',
  leadingIcon,
  trailingIcon,
  ...rest
}: ButtonProps) {
  const cls = [
    'ids-btn',
    `ids-btn--${variant}`,
    `ids-btn--${size}`,
    block ? 'ids-btn--block' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');
  const content = (
    <>
      {leadingIcon}
      {children ? <span>{children}</span> : null}
      {trailingIcon}
    </>
  );
  if (href && !disabled) {
    return (
      <a href={href} className={cls} {...(rest as AnchorHTMLAttributes<HTMLAnchorElement>)}>
        {content}
      </a>
    );
  }
  return (
    <button type={type} className={cls} disabled={disabled} {...rest}>
      {content}
    </button>
  );
}

/* ---- Badge ------------------------------------------------------------- */
export type BadgeTone =
  | 'brand'
  | 'neutral'
  | 'success'
  | 'warning'
  | 'danger'
  | 'info'
  | 'solid';

interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  dot?: boolean;
  icon?: ReactNode;
}

export function Badge({ children, tone = 'brand', dot = false, icon, className = '', ...rest }: BadgeProps) {
  return (
    <span className={`ids-badge ids-badge--${tone} ${className}`.trim()} {...rest}>
      {dot && <span className="ids-badge__dot" />}
      {icon}
      {children}
    </span>
  );
}

/* ---- GradientIcon ------------------------------------------------------ */
const GRADIENTS: Record<string, string> = {
  brand: 'var(--gradient-brand)',
  step1: 'var(--gradient-step-1)',
  step2: 'var(--gradient-step-2)',
  step3: 'var(--gradient-step-3)',
  purple: 'linear-gradient(to bottom right, #8b5cf6, #6366f1)',
  blue: 'linear-gradient(to bottom right, #3b82f6, #06b6d4)',
  amber: 'linear-gradient(to bottom right, #f59e0b, #f97316)',
  green: 'linear-gradient(to bottom right, #22c55e, #10b981)',
  rose: 'linear-gradient(to bottom right, #f43f5e, #ec4899)',
  teal: 'linear-gradient(to bottom right, #14b8a6, #06b6d4)',
};
const GICON_SIZES = { sm: 40, md: 48, lg: 64 } as const;
const GICON_RADII = { sm: 'var(--radius-lg)', md: 'var(--radius-xl)', lg: 'var(--radius-2xl)' } as const;

interface GradientIconProps extends HTMLAttributes<HTMLSpanElement> {
  gradient?: string;
  size?: 'sm' | 'md' | 'lg';
}

export function GradientIcon({
  children,
  gradient = 'brand',
  size = 'md',
  className = '',
  style,
  ...rest
}: GradientIconProps) {
  const px = GICON_SIZES[size] ?? GICON_SIZES.md;
  return (
    <span
      className={`ids-gicon ${className}`.trim()}
      style={{
        width: px,
        height: px,
        borderRadius: GICON_RADII[size] ?? GICON_RADII.md,
        backgroundImage: GRADIENTS[gradient] ?? gradient,
        ...style,
      }}
      {...rest}
    >
      {children}
    </span>
  );
}
export const gradientIconGradients = Object.keys(GRADIENTS);

/* ---- ProgressBar ------------------------------------------------------- */
interface ProgressBarProps extends Omit<HTMLAttributes<HTMLDivElement>, 'color'> {
  value?: number;
  label?: ReactNode;
  showValue?: boolean;
  shimmer?: boolean;
  height?: number;
  color?: string;
}

export function ProgressBar({
  value = 0,
  label,
  showValue = false,
  shimmer = false,
  height = 12,
  color,
  className = '',
  ...rest
}: ProgressBarProps) {
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div className={`ids-progress ${className}`.trim()} {...rest}>
      {(label || showValue) && (
        <div className="ids-progress__head">
          {label && <span className="ids-progress__label">{label}</span>}
          {showValue && <span className="ids-progress__pct">{Math.round(pct)}%</span>}
        </div>
      )}
      <div
        className="ids-progress__track"
        style={{ height }}
        role="progressbar"
        aria-valuenow={Math.round(pct)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className="ids-progress__fill"
          style={{ width: `${pct}%`, ...(color ? { backgroundImage: 'none', background: color } : null) }}
        >
          {shimmer && <span className="ids-progress__shimmer" />}
        </div>
      </div>
    </div>
  );
}

/* ---- SeverityBadge ----------------------------------------------------- */
export type SeverityLevel =
  | 'outdated'
  | 'biased'
  | 'potentially_offensive'
  | 'factually_incorrect';

const SEV_LEVELS: Record<SeverityLevel, { label: string; bg: string; fg: string; dot: string }> = {
  outdated: { label: 'Outdated', bg: 'var(--sev-outdated-bg)', fg: 'var(--sev-outdated-fg)', dot: 'var(--sev-outdated)' },
  biased: { label: 'Biased', bg: 'var(--sev-biased-bg)', fg: 'var(--sev-biased-fg)', dot: 'var(--sev-biased)' },
  potentially_offensive: { label: 'Potentially Offensive', bg: 'var(--sev-offensive-bg)', fg: 'var(--sev-offensive-fg)', dot: 'var(--sev-offensive)' },
  factually_incorrect: { label: 'Factually Incorrect', bg: 'var(--sev-incorrect-bg)', fg: 'var(--sev-incorrect-fg)', dot: 'var(--sev-incorrect)' },
};

interface SeverityBadgeProps extends HTMLAttributes<HTMLSpanElement> {
  level?: SeverityLevel;
  showDot?: boolean;
  label?: ReactNode;
}

export function SeverityBadge({ level = 'outdated', showDot = false, label, className = '', ...rest }: SeverityBadgeProps) {
  const cfg = SEV_LEVELS[level] ?? SEV_LEVELS.outdated;
  return (
    <span className={`ids-sev ${className}`.trim()} style={{ background: cfg.bg, color: cfg.fg }} {...rest}>
      {showDot && <span className="ids-sev__dot" style={{ background: cfg.dot }} />}
      {label ?? cfg.label}
    </span>
  );
}
export const severityLevels = Object.keys(SEV_LEVELS) as SeverityLevel[];

/* ---- StatusBadge ------------------------------------------------------- */
export type StatusKind = 'succeeded' | 'failed' | 'pending' | 'running' | 'queued';

const STATUS_MAP: Record<StatusKind, { label: string; tone: string }> = {
  succeeded: { label: 'succeeded', tone: 'success' },
  failed: { label: 'failed', tone: 'danger' },
  pending: { label: 'pending', tone: 'warning' },
  running: { label: 'running', tone: 'info' },
  queued: { label: 'queued', tone: 'neutral' },
};

interface StatusBadgeProps extends HTMLAttributes<HTMLSpanElement> {
  status?: StatusKind;
  label?: ReactNode;
  dot?: boolean;
}

export function StatusBadge({ status = 'pending', label, dot = true, className = '', ...rest }: StatusBadgeProps) {
  const cfg = STATUS_MAP[status] ?? STATUS_MAP.pending;
  return (
    <span className={`ids-status ids-status--${cfg.tone} ${className}`.trim()} {...rest}>
      {dot && <span className="ids-status__dot" />}
      {label ?? cfg.label}
    </span>
  );
}
export const statusKinds = Object.keys(STATUS_MAP) as StatusKind[];

/* ---- HealthBanner ------------------------------------------------------ */
export type HealthVariant = 'info' | 'error' | 'success' | 'danger';
const HEALTH_TONES: Record<HealthVariant, { bg: string; bd: string; fg: string; icon: string }> = {
  info: { bg: 'rgb(14 165 233 / 0.10)', bd: 'rgb(14 165 233 / 0.35)', fg: '#0369a1', icon: 'ℹ' },
  error: { bg: 'rgb(245 158 11 / 0.12)', bd: 'rgb(245 158 11 / 0.40)', fg: '#b45309', icon: '⚠' },
  success: { bg: 'var(--status-success-bg)', bd: 'rgb(22 163 74 / 0.35)', fg: 'var(--status-success)', icon: '✓' },
  danger: { bg: 'var(--status-danger-bg)', bd: 'rgb(220 38 38 / 0.35)', fg: 'var(--status-danger)', icon: '⚠' },
};

interface HealthBannerProps extends HTMLAttributes<HTMLDivElement> {
  message: ReactNode;
  variant?: HealthVariant;
  icon?: ReactNode;
  linkHref?: string;
  linkText?: string;
  onDismiss?: () => void;
}

export function HealthBanner({
  message,
  variant = 'error',
  icon,
  linkHref,
  linkText,
  onDismiss,
  className = '',
  style,
  ...rest
}: HealthBannerProps) {
  const t = HEALTH_TONES[variant] ?? HEALTH_TONES.error;
  return (
    <div role="status" className={`ids-banner ${className}`.trim()} style={{ background: t.bg, borderColor: t.bd, color: t.fg, ...style }} {...rest}>
      <span className="ids-banner__icon" aria-hidden="true">
        {icon ?? t.icon}
      </span>
      <span className="ids-banner__msg">
        {message}
        {linkHref && linkText && (
          <>
            {' '}
            <a href={linkHref} className="ids-banner__link">
              {linkText}
            </a>
          </>
        )}
      </span>
      {onDismiss && (
        <button type="button" className="ids-banner__close" aria-label="Dismiss" onClick={onDismiss}>
          ×
        </button>
      )}
    </div>
  );
}

/* ---- Tooltip ----------------------------------------------------------- */
interface TooltipProps extends Omit<HTMLAttributes<HTMLSpanElement>, 'content'> {
  content: ReactNode;
  side?: 'top' | 'bottom' | 'left' | 'right';
}

export function Tooltip({ content, side = 'top', children, className = '', ...rest }: TooltipProps) {
  return (
    <span className={`ids-tip ids-tip--${side} ${className}`.trim()} tabIndex={0} {...rest}>
      {children}
      <span className="ids-tip__bubble" role="tooltip">
        {content}
        <span className="ids-tip__arrow" />
      </span>
    </span>
  );
}

/* ---- Input ------------------------------------------------------------- */
interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: ReactNode;
  required?: boolean;
  leadingIcon?: ReactNode;
  error?: ReactNode;
  hint?: ReactNode;
}

export function Input({ label, id, required = false, leadingIcon, error, hint, className = '', ...rest }: InputProps) {
  const inputId =
    id || (typeof label === 'string' ? `ids-input-${label.replace(/\s+/g, '-').toLowerCase()}` : undefined);
  const inputCls = ['ids-input', leadingIcon ? 'ids-input--with-icon' : '', error ? 'ids-input--error' : '', className]
    .filter(Boolean)
    .join(' ');
  return (
    <div className="ids-field">
      {label && (
        <label className="ids-field__label" htmlFor={inputId}>
          {label}
          {required && <span className="ids-field__req">*</span>}
        </label>
      )}
      <div className="ids-input-wrap">
        {leadingIcon && <span className="ids-input-wrap__icon">{leadingIcon}</span>}
        <input id={inputId} className={inputCls} aria-invalid={!!error} {...rest} />
      </div>
      {(error || hint) && <span className={`ids-field__msg ${error ? 'ids-field__msg--error' : ''}`}>{error || hint}</span>}
    </div>
  );
}

/* ---- Textarea ---------------------------------------------------------- */
interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: ReactNode;
  showCount?: boolean;
  footerRight?: ReactNode;
}

export function Textarea({ label, id, rows = 8, value, showCount = false, footerRight, className = '', ...rest }: TextareaProps) {
  const taId =
    id || (typeof label === 'string' ? `ids-ta-${label.replace(/\s+/g, '-').toLowerCase()}` : undefined);
  const count = typeof value === 'string' ? value.length : 0;
  return (
    <div className="ids-ta-field">
      {label && (
        <label className="ids-ta-field__label" htmlFor={taId}>
          {label}
        </label>
      )}
      <textarea id={taId} rows={rows} value={value} className={`ids-textarea ${className}`.trim()} {...rest} />
      {(showCount || footerRight) && (
        <div className="ids-ta-field__footer">
          <span>{showCount ? `${count.toLocaleString()} characters` : ''}</span>
          {footerRight}
        </div>
      )}
    </div>
  );
}

/* ---- Card -------------------------------------------------------------- */
interface CardProps extends HTMLAttributes<HTMLDivElement> {
  variant?: 'glass' | 'solid' | 'muted';
  padding?: 'sm' | 'md' | 'lg';
  radius?: string;
  interactive?: boolean;
  accent?: boolean | string;
}

export function Card({
  children,
  variant = 'glass',
  padding = 'md',
  radius,
  interactive = false,
  accent,
  className = '',
  style,
  ...rest
}: CardProps) {
  const cls = [
    'ids-card',
    `ids-card--${variant}`,
    `ids-card--pad-${padding}`,
    interactive ? 'ids-card--interactive' : '',
    accent ? 'ids-card--accent' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <div
      className={cls}
      style={{
        ...(radius ? { borderRadius: radius } : null),
        ...(accent ? { borderInlineStartColor: accent === true ? 'var(--brand)' : accent } : null),
        ...style,
      }}
      {...rest}
    >
      {children}
    </div>
  );
}

/* ---- FeatureCard ------------------------------------------------------- */
export type FeatureTint = 'purple' | 'blue' | 'amber' | 'green' | 'rose' | 'teal' | 'neutral';
const FEATURE_TINTS: Record<FeatureTint, { bg: string; border: string }> = {
  purple: { bg: 'rgb(147 51 234 / 0.06)', border: 'rgb(147 51 234 / 0.18)' },
  blue: { bg: 'rgb(59 130 246 / 0.06)', border: 'rgb(59 130 246 / 0.18)' },
  amber: { bg: 'rgb(245 158 11 / 0.07)', border: 'rgb(245 158 11 / 0.20)' },
  green: { bg: 'rgb(34 197 94 / 0.06)', border: 'rgb(34 197 94 / 0.18)' },
  rose: { bg: 'rgb(244 63 94 / 0.06)', border: 'rgb(244 63 94 / 0.18)' },
  teal: { bg: 'rgb(20 184 166 / 0.06)', border: 'rgb(20 184 166 / 0.18)' },
  neutral: { bg: 'var(--surface-muted)', border: 'var(--border-subtle)' },
};

interface FeatureCardProps extends Omit<HTMLAttributes<HTMLDivElement>, 'title'> {
  icon?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  gradient?: string;
  tint?: FeatureTint;
  interactive?: boolean;
}

export function FeatureCard({
  icon,
  title,
  description,
  gradient = 'brand',
  tint = 'neutral',
  interactive = true,
  className = '',
  ...rest
}: FeatureCardProps) {
  const t = FEATURE_TINTS[tint] ?? FEATURE_TINTS.neutral;
  return (
    <div
      className={`ids-feature ${interactive ? 'ids-feature--interactive' : ''} ${className}`.trim()}
      style={{ background: t.bg, borderColor: t.border }}
      {...rest}
    >
      {icon && (
        <GradientIcon gradient={gradient} size="md" className="ids-feature__icon">
          {icon}
        </GradientIcon>
      )}
      <div className="ids-feature__body">
        <h3 className="ids-feature__title">{title}</h3>
        {description && <p className="ids-feature__desc">{description}</p>}
      </div>
    </div>
  );
}

/* ---- FindingCard ------------------------------------------------------- */
export interface FindingReference {
  label: string;
  url?: string;
}

interface FindingCardProps extends HTMLAttributes<HTMLDivElement> {
  phrase: ReactNode;
  severity?: SeverityLevel;
  explanation?: ReactNode;
  suggestion?: ReactNode;
  references?: FindingReference[] | null;
}

export function FindingCard({
  phrase,
  severity = 'outdated',
  explanation,
  suggestion,
  references,
  className = '',
  ...rest
}: FindingCardProps) {
  const hasRefs = Array.isArray(references) && references.length > 0;
  return (
    <div className={`ids-finding ${className}`.trim()} {...rest}>
      <div className="ids-finding__head">
        <span className="ids-finding__phrase">{phrase}</span>
        <SeverityBadge level={severity} />
      </div>
      {explanation && <p className="ids-finding__explain">{explanation}</p>}
      {suggestion && (
        <p className="ids-finding__suggest">
          <b>Suggestion:</b> {suggestion}
        </p>
      )}
      {hasRefs ? (
        <div className="ids-finding__refs">
          {references!.map((ref, i) =>
            ref.url ? (
              <a key={i} href={ref.url} target="_blank" rel="noreferrer" className="ids-finding__ref">
                {ref.label}
              </a>
            ) : (
              <span key={i} style={{ color: 'var(--text-muted)' }}>
                {ref.label}
              </span>
            ),
          )}
        </div>
      ) : (
        <p className="ids-finding__unverified">Unverified — no citation</p>
      )}
    </div>
  );
}

/* ---- KpiCard ----------------------------------------------------------- */
export type KpiAccent = 'indigo' | 'purple' | 'green' | 'amber' | 'rose' | 'sky';
const KPI_ACCENTS: Record<KpiAccent, { bg: string; fg: string }> = {
  indigo: { bg: 'rgb(99 102 241 / 0.12)', fg: '#4f46e5' },
  purple: { bg: 'var(--brand-soft)', fg: 'var(--brand)' },
  green: { bg: 'rgb(34 197 94 / 0.12)', fg: '#16a34a' },
  amber: { bg: 'rgb(245 158 11 / 0.14)', fg: '#d97706' },
  rose: { bg: 'rgb(244 63 94 / 0.12)', fg: '#e11d48' },
  sky: { bg: 'rgb(14 165 233 / 0.12)', fg: '#0284c7' },
};

interface KpiCardProps extends HTMLAttributes<HTMLDivElement> {
  label: ReactNode;
  value: ReactNode;
  icon?: ReactNode;
  accent?: KpiAccent;
  change?: { value: number; since?: string };
  compact?: boolean;
}

export function KpiCard({ label, value, icon, accent = 'purple', change, compact = false, className = '', ...rest }: KpiCardProps) {
  const a = KPI_ACCENTS[accent] ?? KPI_ACCENTS.purple;
  const up = (change?.value ?? 0) >= 0;
  return (
    <div className={`ids-kpi ${compact ? 'ids-kpi--compact' : ''} ${className}`.trim()} {...rest}>
      <div className="ids-kpi__row">
        <div>
          <p className="ids-kpi__label">{label}</p>
          <p className="ids-kpi__value">{value}</p>
        </div>
        {icon && (
          <span className="ids-kpi__icon" style={{ background: a.bg, color: a.fg } as CSSProperties}>
            {icon}
          </span>
        )}
      </div>
      {change && (
        <p className={`ids-kpi__change ids-kpi__change--${up ? 'up' : 'down'}`}>
          {up ? '+' : ''}
          {change.value}%{change.since ? ` from ${change.since}` : ''}
        </p>
      )}
    </div>
  );
}
