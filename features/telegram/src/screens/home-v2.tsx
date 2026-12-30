// Home v2 top section (Fase 2, 29 Dec 2026): available + 30-day
// trend, days to payday (period end), 3 rings, due list, last 5.
// New components only; figures come from existing backend payloads
// (summary + read-only account-trend), never recomputed formulas.
// No FX estimate shown (Alex rule: actual broker figures only).
import { useEffect, useState } from 'react'
import {
  getAccountTrend, type AccountTrend, type BudgetHealth,
  type MiniAppSummary, type RecurringOccurrence,
} from '../api'
import { idr, money } from '../privacy'
import { EmptyState, Ring } from '../components/core'
import './home-v2.css'

const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

export function daysToPayday(periodEnd: string | null, today: string) {
  if (!periodEnd) return null
  const end = Date.parse(`${periodEnd}T00:00:00`)
  const now = Date.parse(`${today}T00:00:00`)
  if (Number.isNaN(end) || Number.isNaN(now)) return null
  return Math.max(0, Math.round((end - now) / 86_400_000))
}

function TrendSpark({ initData, trend: injected }: {
  initData: string; trend?: AccountTrend | null
}) {
  const [trend, setTrend] = useState<AccountTrend | null>(injected ?? null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (injected !== undefined) return
    let live = true
    getAccountTrend(initData, '30d')
      .then((t) => { if (live) setTrend(t) })
      .catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [initData, injected])
  const pts = (trend?.buckets ?? []).map((b) => b.available)
  if (failed || pts.length < 2) {
    return <p className="pl2-home-note">
      {failed ? 'Trend unavailable right now.' : 'Not enough data for a 30-day trend yet.'}
    </p>
  }
  const min = Math.min(...pts); const max = Math.max(...pts)
  const span = max - min || 1
  const W = 320; const H = 64
  const line = pts.map((v, i) =>
    `${(i / (pts.length - 1)) * W},${H - 6 - ((v - min) / span) * (H - 12)}`,
  ).join(' ')
  const delta = pts[pts.length - 1] - pts[0]
  return (
    <figure className="pl2-trend">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" preserveAspectRatio="none"
        aria-label={`Available balance, last 30 days, ${delta >= 0 ? 'up' : 'down'} ${idr(Math.abs(delta))}`}>
        <polyline points={line} fill="none" strokeWidth="2.5"
          className={delta < 0 ? 'pl2-trend-neg' : 'pl2-trend-pos'} />
      </svg>
      <figcaption>
        <span>30 days</span>
        <strong className={delta < 0 ? 'pl2-neg' : 'pl2-pos'}>
          {delta >= 0 ? '+' : '−'}{idr(Math.abs(delta))}
        </strong>
      </figcaption>
    </figure>
  )
}

export default function HomeV2Top({ data, activeBudget, initData,
  trend, onPayObligation, onOpenAccounts }: {
  data: MiniAppSummary
  activeBudget: BudgetHealth | null
  initData: string
  trend?: AccountTrend | null
  onPayObligation: (occ: RecurringOccurrence) => void
  onOpenAccounts: () => void
}) {
  const pos = data.position
  const today = data.recurring?.today ?? new Date().toISOString().slice(0, 10)
  const periodEnd = activeBudget?.period.end_date
    ?? data.recurring?.period_end ?? null
  const days = daysToPayday(periodEnd, today)
  const cc = data.debt_health?.debt_items?.find(
    (d) => d.subtype === 'CREDIT_CARD' && d.utilization_pct != null)
  const ccLiab = pos.liability_accounts.find(
    (l) => l.subtype === 'CREDIT_CARD' && l.utilization_pct != null)
  const ccPct = cc?.utilization_pct ?? ccLiab?.utilization_pct ?? null
  const dsr = data.debt_health?.debt_service_ratio_pct ?? null
  const debtLeft = data.debt_health?.debt_remaining ?? null
  const largestDebt = data.debt_health?.debt_items?.[0] ?? null
  const debtItems = (data.debt_health?.debt_items ?? [])
    .filter((d) => d.owed > 0)
  const dues = [
    ...(data.recurring?.overdue ?? []),
    ...(data.recurring?.global_next_due
      && !data.recurring.global_next_due.overdue
      ? [data.recurring.global_next_due] : []),
    ...(data.recurring?.remaining_items ?? [])
      .flatMap((i) => i.occurrences)
      .filter((o) => o.payment_status !== 'paid' && !o.overdue),
  ].filter((o) => o.remaining_amount > 0 && o.payment_status !== 'paid')
    .filter((o, i, arr) => arr.findIndex(
      (x) => x.obligation_id === o.obligation_id && x.date === o.date) === i)
    .sort((a, b) => a.date.localeCompare(b.date)).slice(0, 3)
  const last5 = data.recent.slice(0, 5)
  const reserved = pos.asset_accounts
    .filter((a) => a.reserved && a.currency !== 'USD' && a.active !== false)
    .reduce((s, a) => s + a.balance_as_of, 0)
  return (
    <div className="pl2-home">
      <section className={`pl2-hero pl2-hero--${
        pos.tracked_net_worth < 0 ? 'debt'
          : pos.tracked_net_worth > 0 ? 'assets' : 'equal'}`}
        aria-label="Available balance">
        <p className="pl2-hero-hi">Hi {data.user.first_name}</p>
        <button type="button" className="pl2-hero-main"
          onClick={onOpenAccounts}
          aria-label="Available balance, open accounts">
          <span className="pl2-hero-label">Available balance</span>
          <strong className={pos.available_balance < 0 ? 'pl2-neg' : ''}>
            {idr(pos.available_balance)}
          </strong>
        </button>
        <TrendSpark initData={initData} trend={trend} />
        <div className="pl2-hero-foot">
          <span>{days != null
            ? <><strong>{days} day{days === 1 ? '' : 's'}</strong> to payday
              {periodEnd ? ` · period ends ${fmtDay(periodEnd)}` : ''}</>
            : 'Payday period not set'}</span>
          <span>Net worth <strong>{idr(pos.tracked_net_worth)}</strong></span>
        </div>
        <p className="pl2-hero-status">
          {pos.tracked_net_worth < 0
            ? `Warning: ${pos.tracked_liabilities > 0
              ? 'debt is higher than assets'
              : 'negative asset account'}`
            : pos.tracked_net_worth > 0
              ? 'Assets are higher than debt'
              : 'Assets equal debt'}
        </p>
        {reserved > 0 && (
          <p className="pl2-home-note">{idr(reserved)} reserved, not available</p>)}
        {pos.asset_accounts
          .filter((a) => a.currency === 'USD' && a.active !== false)
          .map((a) => (
            <p className="pl2-home-note" key={a.account_id}>
              {a.name} <strong>{money(a.balance_as_of, 'USD')}</strong>
              {' '}· separate, not converted
            </p>))}
      </section>

      {debtItems.length > 0 && (
      <section className="pl2-card" aria-label="Debt left and utilisation">
        <h2 className="pl2-card-title">Debt left</h2>
        {debtItems.map((d) => {
            const isCc = d.subtype === 'CREDIT_CARD'
            const pct = isCc ? d.utilization_pct : d.remaining_pct
            const basis = isCc ? d.credit_limit : d.recorded_principal
            return (
              <div className="pl2-debt-row" key={d.account_id ?? d.name}>
                <div className="pl2-debt-head">
                  <span>{d.name}</span>
                  <strong>{idr(d.owed)}{pct != null
                    ? ` · ${pct}% ${isCc ? 'of limit used' : 'left'}` : ''}</strong>
                </div>
                {pct != null && basis != null && (
                  <div className="pl2-debt-bar" role="img"
                    aria-label={`${d.name}: ${idr(basis)} ${isCc ? 'limit' : 'recorded principal'} to ${idr(d.owed)} remaining, ${pct} percent ${isCc ? 'of limit used' : 'left'}`}>
                    <div className="pl2-debt-bar-fill"
                      style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} />
                  </div>)}
                <p className="pl2-home-note">
                  {isCc && basis != null
                    ? `Limit ${idr(basis)}${d.available_limit != null ? ` · ${idr(d.available_limit)} free` : ''}`
                    : basis != null
                      ? `From ${idr(basis)} total${d.paid_recorded != null ? ` · paid ${idr(d.paid_recorded)}` : ''}${d.installment?.paid_count != null ? ` · ${d.installment.paid_count}/${d.installment.total_count} paid, ${d.installment.remaining_count} left` : ''}`
                      : 'No recorded basis'}
                </p>
              </div>)
          })}
        <div className="pl2-rings pl2-rings--2">
          {ccPct != null
            ? <Ring value={ccPct} max={100} label="Card limit"
                caption={cc?.available_limit != null
                  ? `${idr(cc.available_limit)} free` : undefined} />
            : <div className="pl2-ring-empty"><strong>—</strong>
                <span>Card limit</span><small>not set</small></div>}
          {dsr != null
            ? <Ring value={dsr} max={100} label="Installments"
                caption="of monthly income" />
            : <div className="pl2-ring-empty"><strong>—</strong>
                <span>Installments</span><small>not enough data</small></div>}
        </div>
        {debtLeft?.remaining_pct != null && (
          <p className="pl2-home-note">
            Paid {debtLeft.paid_pct}% of recorded debt
            {largestDebt?.share_pct != null
              ? ` · largest ${largestDebt.name} ${largestDebt.share_pct}% of total debt`
              : ''}
            {debtLeft.basis_coverage_pct != null
              && debtLeft.basis_coverage_pct < 100
              ? ` · basis covers ${debtLeft.basis_coverage_pct}% of total debt (card excluded)`
              : ' · of recorded principal'}
          </p>)}
      </section>)}

      <section className="pl2-card" aria-label="Due payments">
        <h2 className="pl2-card-title">Due payments</h2>
        {dues.length === 0
          ? <EmptyState title="Nothing due"
              hint="Upcoming obligations appear here." />
          : dues.map((o) => (
            <button key={`${o.obligation_id}-${o.date}`} type="button"
              className={`pl2-due${o.overdue ? ' is-overdue' : ''}`}
              aria-label={`Pay ${o.name} ${idr(o.remaining_amount)} due ${fmtDay(o.date)}`}
              onClick={() => onPayObligation(o)}>
              <span className="pl2-due-main">
                <strong>{o.name}</strong>
                <small>{o.overdue
                  ? `Overdue ${o.days_late}d · ${fmtDay(o.date)}`
                  : `Due ${fmtDay(o.date)}`}
                  {o.payment_status === 'partial' ? ' · partial' : ''}</small>
              </span>
              <strong className="pl2-neg">{idr(o.remaining_amount)}</strong>
              <span aria-hidden="true">Pay ›</span>
            </button>))}
      </section>

      <section className="pl2-card" aria-label="Recent transactions">
        <h2 className="pl2-card-title">Last 5 transactions</h2>
        {last5.length === 0
          ? <EmptyState title="No transactions yet"
              hint="Your latest activity appears here." />
          : last5.map((tx) => {
            const amt = Math.max(0, ...tx.movements.map(
              (m) => Math.abs(m.balance_delta)))
            const sign = tx.tx_type === 'EXPENSE' ? '−'
              : tx.tx_type === 'INCOME' ? '+' : ''
            return (
              <div className="pl2-tx" key={tx.id}>
                <span className="pl2-due-main">
                  <strong>{tx.description || tx.tx_type.replaceAll('_', ' ')}</strong>
                  <small>{fmtDay(tx.tx_date)}</small>
                </span>
                <strong className={sign === '−' ? 'pl2-neg'
                  : sign === '+' ? 'pl2-pos' : ''}>
                  {sign}{idr(amt)}
                </strong>
              </div>)
          })}
      </section>
    </div>
  )
}
