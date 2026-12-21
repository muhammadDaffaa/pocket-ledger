import type { MiniAppSummary } from './api'
import { idr, money } from './privacy'

type Goal = MiniAppSummary['goals'][number]

/** Linked-account breakdown for one goal: native balance per
 *  account, USD shown with its IDR estimate (or MISSING when no
 *  stored FX rate). Balances follow the privacy mask. */
export default function GoalBreakdown({ goal }: { goal: Goal }) {
  const linked = goal.linked_accounts ?? []
  if (!linked.length) {
    return <small className="tma-muted tma-goal-breakdown">
      No linked account</small>
  }
  return (
    <span className="tma-goal-breakdown">
      {linked.map((a) => (
        <small className="tma-muted" key={a.account_id}>
          {a.name}{a.description ? ` · 📍 ${a.description}` : ''} · {money(a.balance, a.currency)}
          {a.currency === 'USD' && (a.balance_idr != null
            ? ` ≈ ${idr(a.balance_idr)} est.`
            : ' · IDR conversion MISSING')}
        </small>
      ))}
      {goal.fx && (
        <small className="tma-muted">
          USD at Rp{goal.fx.rate.toLocaleString('id-ID')}/USD ·{' '}
          {goal.fx.rate_date} · {goal.fx.source}
          {goal.fx.stale ? ' · stale rate' : ''} (estimate)
        </small>
      )}
      {!goal.fx && goal.conversion_missing && (
        <small className="tma-muted">
          USD excluded from total: FX rate MISSING
        </small>
      )}
    </span>
  )
}
