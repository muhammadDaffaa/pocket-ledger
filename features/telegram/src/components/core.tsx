// UI v2 core components (Fase 1, 29 Dec 2026). New components only;
// screens adopt them phase by phase, never mixed old+new in one screen.
export function Ring({ value, max, label, caption }: {
  value: number; max: number; label: string; caption?: string
}) {
  const pct = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0
  const r = 34; const c = 2 * Math.PI * r
  const tone = pct >= 100 ? 'neg' : pct >= 85 ? 'warn' : 'pos'
  return (
    <figure className="pl2-ring" role="img"
      aria-label={`${label}: ${Math.round(pct)} percent`}>
      <svg viewBox="0 0 84 84" aria-hidden="true">
        <circle className="pl2-ring-track" cx="42" cy="42" r={r} />
        <circle className={`pl2-ring-fill pl2-ring-${tone}`} cx="42" cy="42" r={r}
          strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} />
      </svg>
      <figcaption>
        <strong>{Math.round(pct)}%</strong>
        <span>{label}</span>
        {caption && <small>{caption}</small>}
      </figcaption>
    </figure>
  )
}

export function SegmentedTabs<T extends string>({ options, value, onChange, label }: {
  options: { id: T; label: string }[]; value: T
  onChange: (id: T) => void; label: string
}) {
  return (
    <div className="pl2-segmented" role="tablist" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" role="tab"
          aria-selected={value === o.id}
          className={value === o.id ? 'is-active' : ''}
          onClick={() => onChange(o.id)}>{o.label}</button>
      ))}
    </div>
  )
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="pl2-empty" role="status">
      <strong>{title}</strong>
      {hint && <span>{hint}</span>}
    </div>
  )
}
