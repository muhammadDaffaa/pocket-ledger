import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react'

// Core UI primitives (G3, 28 Dec 2026). New system, semantic tokens
// only (pl- classes in styles.css). Not installed into screens yet;
// screens migrate per gate G4+.

export function Card({ title, children, className, ariaLabel }: {
  title?: string; children: ReactNode; className?: string
  ariaLabel?: string
}) {
  return (
    <section aria-label={ariaLabel}
      className={`pl-card${className ? ` ${className}` : ''}`}>
      {title && <h3 className="pl-card-title">{title}</h3>}
      {children}
    </section>
  )
}

export function Row({ label, sub, value, leading, onClick, ariaLabel }: {
  label: ReactNode; sub?: ReactNode; value?: ReactNode
  leading?: ReactNode; onClick?: () => void; ariaLabel?: string
}) {
  const body = (<>
    {leading && <span className="pl-row-leading">{leading}</span>}
    <span className="pl-row-main">
      <span className="pl-row-label">{label}</span>
      {sub && <small className="pl-row-sub">{sub}</small>}
    </span>
    {value !== undefined && <strong className="pl-row-value">{value}</strong>}
  </>)
  return onClick
    ? <button type="button" className="pl-row pl-row-button" onClick={onClick}
        aria-label={ariaLabel}>{body}</button>
    : <div className="pl-row">{body}</div>
}

export type PillTone = 'neutral' | 'accent' | 'pos' | 'neg' | 'warn'

export function Pill({ tone = 'neutral', children }: {
  tone?: PillTone; children: ReactNode
}) {
  return <span className={`pl-pill pl-pill-${tone}`}>{children}</span>
}

export function Bar({ value, max, over, warn, label, color }: {
  value: number; max: number; over?: boolean; warn?: boolean; label: string
  color?: string
}) {
  const pct = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0
  const isOver = over ?? (max > 0 && value > max)
  return (
    <div className={`pl-bar${warn && !isOver ? ' pl-bar-warn' : ''}`} role="progressbar" aria-label={label}
      aria-valuemin={0} aria-valuemax={Math.max(0, Math.round(max))}
      aria-valuenow={Math.max(0, Math.round(Math.min(value, max > 0 ? max : value)))}>
      <div className={isOver ? 'pl-bar-fill over' : 'pl-bar-fill'}
        style={{ transform: `scaleX(${pct})`,
          ...(color && !isOver ? { background: color } : {}) }} />
    </div>
  )
}

export function Segmented<T extends string>({ options, value, onChange, ariaLabel }: {
  options: { id: T; label: string }[]; value: T
  onChange: (id: T) => void; ariaLabel: string
}) {
  return (
    <div className="pl-seg" role="tablist" aria-label={ariaLabel}>
      {options.map((o) => (
        <button key={o.id} type="button" role="tab"
          aria-selected={value === o.id}
          className={value === o.id ? 'on' : ''}
          onClick={() => onChange(o.id)}>{o.label}</button>
      ))}
    </div>
  )
}

export type ButtonVariant = 'primary' | 'secondary' | 'danger'

export function Button({ variant = 'primary', className, type = 'button', ref, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: ButtonVariant; ref?: Ref<HTMLButtonElement>
  }) {
  return (
    <button ref={ref} type={type}
      className={`pl-btn pl-btn-${variant}${className ? ` ${className}` : ''}`}
      {...rest} />
  )
}

export function EmptyState({ icon, title, hint, action }: {
  icon?: string; title: string; hint?: string; action?: ReactNode
}) {
  return (
    <div className="pl-empty">
      {icon && <div className="pl-empty-icon" aria-hidden="true">{icon}</div>}
      <p className="pl-empty-title">{title}</p>
      {hint && <p className="pl-empty-hint">{hint}</p>}
      {action}
    </div>
  )
}
