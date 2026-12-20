import { useState } from 'react'
import type { MiniAppSummary } from './api'
import { deriveSetup, type SetupGroup } from './setupChecklist'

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
  const [dismissedSig, setDismissedSig] = useState<string | null>(() => {
    try { return sessionStorage.getItem(DISMISS_KEY) } catch { return null }
  })
  if (setup.complete) return null

  if (dismissedSig === setup.signature) {
    return (
      <button type="button" className="tma-setup-reopen"
        onClick={() => {
          try { sessionStorage.removeItem(DISMISS_KEY) } catch { /* private mode */ }
          setDismissedSig(null)
        }}>
        🧭 Setup checklist · {setup.left} left · Show ›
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
    <div className="tma-card tma-setup">
      <div className="tma-setup-head">
        <h2 className="tma-card-title">🧭 Setup checklist</h2>
        <span className="tma-collapse-badge">
          {setup.done}/{setup.total} done</span>
        <button type="button" className="tma-setup-dismiss"
          aria-label="Hide setup checklist for this session"
          onClick={() => {
            try {
              sessionStorage.setItem(DISMISS_KEY, setup.signature)
            } catch { /* private mode */ }
            setDismissedSig(setup.signature)
          }}>✕</button>
      </div>
      <div className="tma-bar tma-setup-bar" role="progressbar"
        aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
        aria-label={`Setup ${pct} percent complete, ${setup.left} items left`}>
        <div style={{ transform: `scaleX(${(pct)/100})` }} />
      </div>
      {setup.groups.map((g) => (
        <button type="button" key={g.id} className="tma-setup-row"
          aria-label={`${g.title}: ${g.detail}. ${g.missing} left. Open.`}
          onClick={() => open(g)}>
          <span className="tma-setup-icon" aria-hidden="true">{g.icon}</span>
          <span className="tma-setup-text">
            <strong>{g.title}</strong>
            <small className="tma-muted">{g.detail}</small>
          </span>
          <span className="tma-setup-left">{g.missing} left ›</span>
        </button>
      ))}
    </div>
  )
}
