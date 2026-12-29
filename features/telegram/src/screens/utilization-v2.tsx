// Utilization v2 (Fase 3, 29 Dec 2026): Budget > Utilization.
// Budget per category (used / remaining / over), card limit, debt
// payoff progress, savings targets, locked vs usable composition.
// Figures come from the backend summary payload only (budget health,
// debt health, goals, position); no second formula is introduced —
// bars only scale backend numbers for display. USD stays separate.
import type { BudgetHealth, MiniAppSummary } from '../api'
import { idr, money } from '../privacy'
import { EmptyState } from '../components/core'
import { Icon } from '../components/icons'
import './budget-v2.css'

function UtilBar({ value, max, over, label }: {
  value: number; max: number; over?: boolean; label: string
}) {
  const pct = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0
  return (
    <div className="pl2-util-bar" role="progressbar" aria-label={label}
      aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
      <div className={over ? 'is-over' : pct >= 85 ? 'is-warn' : ''}
        style={{ width: `${pct}%` }} />
    </div>
  )
}

export default function UtilizationV2({ data, budget }: {
  data: MiniAppSummary
  budget: BudgetHealth | null
}) {
  const pos = data.position
  const parents = budget?.parents ?? []
  const ccItems = (data.debt_health?.debt_items ?? [])
    .filter((d) => d.subtype === 'CREDIT_CARD')
  const ccFallback = pos.liability_accounts
    .filter((l) => l.subtype === 'CREDIT_CARD')
  const debts = (data.debt_health?.debt_items ?? [])
    .filter((d) => d.owed > 0 || (d.recorded_principal ?? 0) > 0)
  const goals = data.goals ?? []
  const usable = pos.available_balance
  const totalAssets = pos.tracked_assets
  const lockedAccounts = pos.asset_accounts.filter(
    (a) => a.active !== false && a.currency !== 'USD'
      && (a.reserved || ['STOCKS', 'MUTUAL_FUND', 'BROKERAGE', 'INVESTMENT']
        .includes((a.subtype ?? '').toUpperCase())))
  const usdAccounts = pos.asset_accounts.filter(
    (a) => a.active !== false && a.currency === 'USD')
  const usablePct = totalAssets > 0
    ? Math.min(100, Math.max(0, (usable / totalAssets) * 100)) : null

  return (
    <div className="pl2-budget-tab">
      <section className="pl2-card" aria-label="Budget utilization">
        <h2 className="pl2-card-title">Budget by category</h2>
        {parents.length === 0
          ? <EmptyState title="No budget yet"
              hint="Set category ceilings in the Budget tab." />
          : parents.map((p) => {
            const over = p.ceiling > 0 && p.actual > p.ceiling
            return (
              <div className="pl2-util-row" key={p.id}>
                <div className="pl2-util-head">
                  <strong>{p.name}</strong>
                  {p.ceiling > 0
                    ? <span className={over ? 'pl2-neg' : ''}>
                        {over
                          ? `Over by ${idr(p.actual - p.ceiling)}`
                          : `${idr(p.remaining)} left`}
                      </span>
                    : <span className="pl2-muted">ceiling not set</span>}
                </div>
                {p.ceiling > 0
                  ? <>
                      <UtilBar value={p.actual} max={p.ceiling} over={over}
                        label={`${p.name} used ${idr(p.actual)} of ${idr(p.ceiling)}`} />
                      <small className="pl2-muted">
                        Used {idr(p.actual)} of {idr(p.ceiling)}
                        {p.utilization != null
                          ? ` · ${Math.round(p.utilization)}%` : ''}
                      </small>
                    </>
                  : <small className="pl2-muted">
                      Used {idr(p.actual)} · set a ceiling to track the rest
                    </small>}
              </div>
            )
          })}
      </section>

      <section className="pl2-card" aria-label="Card limit utilization">
        <h2 className="pl2-card-title">Card limit</h2>
        {ccItems.length === 0 && ccFallback.length === 0
          ? <EmptyState title="No credit card"
              hint="Card limit usage appears once a card account exists." />
          : ccItems.length > 0
            ? ccItems.map((d) => (
              <div className="pl2-util-row" key={d.account_id ?? d.name}>
                <div className="pl2-util-head">
                  <strong>{d.name}</strong>
                  <span>{d.credit_limit != null
                    ? `${idr(d.owed)} of ${idr(d.credit_limit)}`
                    : 'limit not set'}</span>
                </div>
                {d.credit_limit != null && d.utilization_pct != null
                  ? <>
                      <UtilBar value={d.owed} max={d.credit_limit}
                        over={d.owed > d.credit_limit}
                        label={`${d.name} limit used ${Math.round(d.utilization_pct)} percent`} />
                      <small className="pl2-muted">
                        {Math.round(d.utilization_pct)}% used
                        {d.available_limit != null
                          ? ` · ${idr(d.available_limit)} free` : ''}
                      </small>
                    </>
                  : <small className="pl2-muted">
                      Owed {idr(d.owed)} · set the limit in Settings
                    </small>}
              </div>
            ))
            : ccFallback.map((l) => (
              <div className="pl2-util-row" key={l.account_id}>
                <div className="pl2-util-head">
                  <strong>{l.name}</strong>
                  <span>{l.credit_limit
                    ? `${idr(l.balance_as_of)} of ${idr(l.credit_limit)}`
                    : 'limit not set'}</span>
                </div>
                {l.credit_limit && l.utilization_pct != null
                  ? <>
                      <UtilBar value={l.balance_as_of} max={l.credit_limit}
                        over={l.balance_as_of > l.credit_limit}
                        label={`${l.name} limit used ${Math.round(l.utilization_pct)} percent`} />
                      <small className="pl2-muted">
                        {Math.round(l.utilization_pct)}% used
                        {l.available_limit != null
                          ? ` · ${idr(l.available_limit)} free` : ''}
                      </small>
                    </>
                  : <small className="pl2-muted">
                      Owed {idr(l.balance_as_of)} · set the limit in Settings
                    </small>}
              </div>
            ))}
      </section>

      <section className="pl2-card" aria-label="Debt payoff progress">
        <h2 className="pl2-card-title">Debt payoff</h2>
        {debts.length === 0
          ? <EmptyState title="No debt tracked"
              hint="Payoff progress appears once a debt is recorded." />
          : debts.map((d) => {
            const paidPct = d.remaining_pct != null
              ? Math.min(100, Math.max(0, 100 - d.remaining_pct)) : null
            return (
              <div className="pl2-util-row" key={d.account_id ?? d.name}>
                <div className="pl2-util-head">
                  <strong>{d.name}</strong>
                  <span className={d.owed > 0 ? 'pl2-neg' : 'pl2-pos'}>
                    {d.owed > 0 ? `${idr(d.owed)} left` : 'Paid off'}
                  </span>
                </div>
                {paidPct != null && d.recorded_principal != null
                  ? <>
                      <UtilBar value={paidPct} max={100}
                        label={`${d.name} ${Math.round(paidPct)} percent paid off`} />
                      <small className="pl2-muted">
                        {Math.round(paidPct)}% paid
                        {d.paid_recorded != null
                          ? ` · ${idr(d.paid_recorded)} of ${idr(d.recorded_principal)}` : ''}
                        {d.installment
                          ? ` · ${d.installment.remaining_count} payments left` : ''}
                      </small>
                    </>
                  : <small className="pl2-muted">
                      Not enough data for payoff progress yet
                      {d.installment
                        ? ` · ${d.installment.remaining_count} payments left` : ''}
                    </small>}
              </div>
            )
          })}
      </section>

      <section className="pl2-card" aria-label="Savings targets">
        <h2 className="pl2-card-title">Savings targets</h2>
        {goals.length === 0
          ? <EmptyState title="No savings target yet"
              hint="Add a target in Settings to track progress here." />
          : goals.map((g) => {
            const current = g.current_saved ?? g.current_amount ?? null
            const target = g.target_amount ?? null
            return (
              <div className="pl2-util-row" key={g.id}>
                <div className="pl2-util-head">
                  <strong>{g.name}</strong>
                  <span>{current != null && target
                    ? `${idr(current)} of ${idr(target)}`
                    : 'target not set'}</span>
                </div>
                {current != null && target
                  ? <>
                      <UtilBar value={current} max={target}
                        label={`${g.name} saved ${idr(current)} of ${idr(target)}`} />
                      <small className="pl2-muted">
                        {g.progress_percent != null
                          ? `${Math.round(g.progress_percent)}% saved`
                          : 'Progress from linked accounts'}
                        {g.target_date ? ` · target ${g.target_date}` : ''}
                      </small>
                    </>
                  : <small className="pl2-muted">
                      Set a target amount to track progress
                    </small>}
              </div>
            )
          })}
      </section>

      <section className="pl2-card" aria-label="Locked versus usable">
        <h2 className="pl2-card-title">Usable vs locked</h2>
        <div className="pl2-detail">
          <span>Usable now <strong>{idr(usable)}</strong></span>
          <span>Total assets (IDR) <strong>{idr(totalAssets)}</strong></span>
          {usablePct != null && (
            <span className="pl2-muted">
              {Math.round(usablePct)}% of tracked IDR assets is usable;
              the rest is locked, reserved or invested.
            </span>)}
        </div>
        {usablePct != null && (
          <div className="pl2-compose" role="img"
            aria-label={`Usable ${idr(usable)} of total assets ${idr(totalAssets)}`}>
            <div style={{ width: `${usablePct}%` }} />
          </div>
        )}
        {lockedAccounts.length === 0
          ? <p className="pl2-muted">No locked or reserved IDR accounts.</p>
          : lockedAccounts.map((a) => (
            <div className="pl2-util-head" key={a.account_id}>
              <span><Icon name="lock" size={14} /> {a.name}
                <small className="pl2-muted">
                  {' '}· {(a.subtype ?? 'locked').replaceAll('_', ' ').toLowerCase()}
                  {a.reserved ? ' · reserved' : ''}</small></span>
              <strong>{idr(a.balance_as_of)}</strong>
            </div>
          ))}
        {usdAccounts.map((a) => (
          <div className="pl2-util-head" key={a.account_id}>
            <span>{a.name}
              <small className="pl2-muted"> · USD, separate, not converted</small>
            </span>
            <strong>{money(a.balance_as_of, 'USD')}</strong>
          </div>
        ))}
      </section>
    </div>
  )
}
