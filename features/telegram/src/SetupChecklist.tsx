import { useState } from 'react'
import type { MiniAppSummary } from './api'
import { deriveSetup, type SetupGroup } from './setupChecklist'
import { Bar, Card, Pill } from './components'

const DISMISS_KEY = 'pl-setup-dismissed'

/** Home setup checklist: derived from real state, tap goes to the
 *  relevant editor/tab, hides itself when complete. Dismissal is
 *  session-only and tied to the exact missing set — if something
 *  new goes missing the card resurfaces; a small reopen row stays. */
export default function SetupChecklist({ data, onOpenBudget,
  onOpenAccounts, onOpenRecurring }: {
  data: MiniAppSummary
  onOpenBudget: (periodId: number | null,
    categoryId: number | null) => void
  onOpenAccounts: () => void
  onOpenRecurring: (prefillName: string | null) => void
}) {
  const setup = deriveSetup(data)
  const [cardOpen, setCardOpen] = useState(() => { try { return localStorage.getItem('pl-setup-open') !== '0' } catch { return true } })
  const [dismissedSig, setDismissedSig] = useState<string | null>(() => {
    try { return sessionStorage.getItem(DISMISS_KEY) } catch { return null }
  })
  if (setup.complete) return null

  if (dismissedSig === setup.signature) {
    return (
      <button type="button" className="pl-setup-reopen"
        onClick={() => {
          try { sessionStorage.removeItem(DISMISS_KEY) } catch { /* private mode */ }
          setDismissedSig(null)
        }}>
        Setup checklist · {setup.left} left · Show ›
      </button>
    )
  }

  const pct = setup.total > 0
    ? Math.round((setup.done / setup.total) * 100) : 0
  const open = (g: SetupGroup) => {
    if (g.id === 'ceilings') {
      onOpenBudget(setup.ceilingPeriodId, setup.firstMissingCeilingId)
    } else if (g.id === 'opening') {
      onOpenAccounts()
    } else {
      onOpenRecurring(setup.firstMissingRecurringName)
    }
  }

  return (
    <Card className="pl-setup">
      <div className="pl-setup-head">
        <button type="button" className="pl-collapse-head" aria-expanded={cardOpen}
          onClick={() => { const n = !cardOpen; setCardOpen(n); try { localStorage.setItem('pl-setup-open', n ? '1' : '0') } catch { /* private mode */ } }}>
          <span className="pl-card-title">Setup checklist</span>
          <span className="pl-collapse-action">{cardOpen ? 'Close ▾' : 'Open ▸'}</span>
        </button>
        <Pill>{setup.done}/{setup.total} done</Pill>
        <button type="button" className="pl-setup-dismiss"
          aria-label="Hide setup checklist for this session"
          onClick={() => {
            try {
              sessionStorage.setItem(DISMISS_KEY, setup.signature)
            } catch { /* private mode */ }
            setDismissedSig(setup.signature)
          }}>✕</button>
      </div>
      {cardOpen && (<><Bar value={setup.done} max={setup.total}
        label={`Setup ${pct} percent complete, ${setup.left} items left`} />
      {setup.groups.map((g) => (
        <button type="button" key={g.id} className="pl-setup-row"
          aria-label={`${g.title}: ${g.detail}. ${g.missing} left. Open.`}
          onClick={() => open(g)}>
          <span className="pl-setup-icon" aria-hidden="true">{g.icon}</span>
          <span className="pl-setup-text">
            <strong>{g.title}</strong>
            <small className="pl-muted">{g.detail}</small>
          </span>
          <span className="pl-setup-left">{g.missing} left ›</span>
        </button>
      ))}</>)}
    </Card>
  )
}
