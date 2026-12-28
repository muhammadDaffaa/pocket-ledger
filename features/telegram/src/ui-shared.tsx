import type { ReactNode } from 'react'
import { Card } from './components'

// Shared Mini App helpers (G2 extraction from App.tsx, verbatim).
// Display amounts go through privacy.ts: masked globally when the
// eye toggle is on; idrRaw only for toasts/confirm dialogs.
export const fmtDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}
export const periodLabel = (per: { start_date: string; end_date: string; is_current?: boolean }) =>
  `${fmtDate(per.start_date)} → ${fmtDate(per.end_date)} (${per.is_current ? 'active' : 'planned'})`
export function loadUiState<T>(key: string, fallback: T): T {
  try {
    const raw = sessionStorage.getItem(`pl-ui-${key}`)
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback
  } catch { return fallback }
}
export function saveUiState(key: string, value: unknown) {
  try { sessionStorage.setItem(`pl-ui-${key}`, JSON.stringify(value)) } catch { /* private mode */ }
}
export const errText = (e: unknown, fallback: string) =>
  e instanceof Error && e.message ? e.message : fallback

export type Tab = 'home' | 'transactions' | 'budget' | 'settings'
export const TABS: { id: Tab; icon: string; label: string }[] = [
  { id: 'home', icon: '🏠', label: 'Home' },
  { id: 'budget', icon: '📊', label: 'Budget' },
  { id: 'transactions', icon: '🧾', label: 'Transactions' },
  { id: 'settings', icon: '⚙️', label: 'Settings' },
]

export function Collapsible({ title, open, onToggle, badge, summary, children }: {
  title: string; open: boolean; onToggle: () => void; badge?: string
  summary?: ReactNode; children: ReactNode
}) {
  return (
    <Card>
      <button className="pl-collapse-head" onClick={onToggle} aria-expanded={open}>
        <span className="pl-card-title">{title}</span>
        {badge && <span className="pl-collapse-badge">{badge}</span>}
        <span className="pl-collapse-action">{open ? 'Close ▾' : 'Open ▸'}</span>
      </button>
      {!open && summary && <p className="pl-muted pl-hint">{summary}</p>}
      {open && <div className="pl-collapse-body">{children}</div>}
    </Card>
  )
}
