// Insight v2 (Fase 3, 29 Dec 2026): Budget > Insight sub-tab.
// In vs out per payday period (max 6), current vs previous at the
// same day N, top-5 category deltas, balance/assets/debt trend.
// Every figure is backend-computed (period-comparison +
// account-trend read-only endpoints); transfers never count as
// expense server-side. No FX estimate; USD stays separate.
import { useEffect, useState, type ReactNode } from 'react'
import {
  getAccountTrend, getPeriodComparison,
  type AccountTrend, type PeriodComparison,
} from '../api'
import { compactIdr, idr, signedIdr } from '../privacy'
import { EmptyState } from '../components/core'
import { Icon } from '../components/icons'
import './budget-v2.css'

const fmtDay = (iso: string | null) => {
  if (!iso) return ''
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

function InOutBars({ data }: { data: PeriodComparison }) {
  const periods = data.periods.slice(-6)
  const [selected, setSelected] = useState<number | null>(null)
  if (periods.length === 0) {
    return <EmptyState title="Not enough data yet"
      hint="Period comparison appears after your first budget period starts." />
  }
  const max = Math.max(1, ...periods.flatMap((p) => [p.income, p.expense]))
  const sel = periods.find((p) => p.budget_period_id === selected)
    ?? periods[periods.length - 1]
  return (
    <div>
      <div className="pl2-bars" role="group"
        aria-label="Income versus expense per period, tap a period for detail">
        {periods.map((p) => (
          <button key={p.budget_period_id} type="button"
            className={`pl2-bar-col${p.budget_period_id === sel.budget_period_id ? ' is-selected' : ''}`}
            aria-pressed={p.budget_period_id === sel.budget_period_id}
            aria-label={`${p.label}${p.is_partial ? ', in progress' : ''}: in ${idr(p.income)}, out ${idr(p.expense)}`}
            onClick={() => setSelected(p.budget_period_id)}>
            <span className="pl2-bar-pair" aria-hidden="true">
              <span className="pl2-bar pl2-bar-in"
                style={{ height: `${Math.max(2, (p.income / max) * 100)}%` }} />
              <span className="pl2-bar pl2-bar-out"
                style={{ height: `${Math.max(2, (p.expense / max) * 100)}%` }} />
            </span>
            <span className="pl2-bar-label">{p.short_label}
              {p.is_current ? ' · now' : ''}</span>
          </button>
        ))}
      </div>
      <p className="pl2-legend" aria-hidden="true">
        <span className="pl2-dot pl2-dot-in" /> In
        <span className="pl2-dot pl2-dot-out" /> Out
        <span className="pl2-legend-note">Tap a period for detail</span>
      </p>
      <div className="pl2-detail" aria-live="polite">
        <strong>{sel.label}{sel.is_partial ? ' · in progress' : ''}</strong>
        <span>In <strong className="pl2-pos">{idr(sel.income)}</strong></span>
        <span>Out <strong className="pl2-neg">{idr(sel.expense)}</strong></span>
        <span>Net <strong className={sel.net < 0 ? 'pl2-neg' : sel.net > 0 ? 'pl2-pos' : 'pl2-muted'}>
          {signedIdr(sel.net)}</strong></span>
      </div>
    </div>
  )
}

function DayN({ data }: { data: PeriodComparison }) {
  const comp = data.comparison
  if (!comp) {
    return <EmptyState title="Not enough data yet"
      hint="Needs an active budget period." />
  }
  if (comp.previous_expense == null || comp.delta == null) {
    return (
      <div className="pl2-detail">
        <strong>Day {comp.day_n} of this period</strong>
        <span>Out so far <strong>{idr(comp.current_expense)}</strong></span>
        <span className="pl2-muted">Not enough data: no previous period
          to compare at day {comp.day_n}.</span>
      </div>
    )
  }
  const more = comp.delta > 0
  return (
    <div>
      <div className="pl2-detail">
        <strong>Day {comp.day_n}: out {idr(comp.current_expense)} vs
          {' '}{idr(comp.previous_expense)} last period</strong>
        <span className={more ? 'pl2-neg' : comp.delta < 0 ? 'pl2-pos' : 'pl2-muted'}>
          <Icon name={more ? 'up' : 'down'} size={14} />{' '}
          {more ? 'Spending more' : comp.delta < 0
            ? 'Spending less' : 'Same'} by {idr(Math.abs(comp.delta))}
          {comp.delta_pct != null
            ? ` (${comp.delta_pct > 0 ? '+' : ''}${comp.delta_pct}%)` : ''}
        </span>
        <span className="pl2-muted">
          {fmtDay(comp.current_start)}–today vs {fmtDay(comp.previous_start)}
          –{fmtDay(comp.previous_window_end)} · transfers excluded</span>
      </div>
      {comp.categories.length === 0
        ? <p className="pl2-muted">No category change vs last period
            at day {comp.day_n}.</p>
        : (
          <ul className="pl2-delta-list">
            {comp.categories.map((c) => (
              <li key={c.category_id ?? c.name}>
                <span className="pl2-delta-main">
                  <strong>{c.name}</strong>
                  <small>{idr(c.previous)} → {idr(c.current)}</small>
                </span>
                <strong className={c.direction === 'up' ? 'pl2-neg' : 'pl2-pos'}>
                  <Icon name={c.direction === 'up' ? 'up' : 'down'} size={14} />{' '}
                  {c.direction} {idr(Math.abs(c.delta))}
                </strong>
              </li>
            ))}
          </ul>
        )}
    </div>
  )
}

const SERIES = [
  { key: 'available', label: 'Balance', cls: 'pl2-line-balance' },
  { key: 'total_assets', label: 'Assets', cls: 'pl2-line-assets' },
  { key: 'debt', label: 'Debt', cls: 'pl2-line-debt' },
] as const

function BalanceTrend({ initData, trend: injected }: {
  initData: string; trend?: AccountTrend | null
}) {
  const [trend, setTrend] = useState<AccountTrend | null>(injected ?? null)
  const [failed, setFailed] = useState(false)
  const [selected, setSelected] = useState<number | null>(null)
  useEffect(() => {
    if (injected !== undefined) return
    let live = true
    getAccountTrend(initData, 'cycles')
      .then((t) => { if (live) setTrend(t) })
      .catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [initData, injected])
  const buckets = trend?.buckets ?? []
  if (failed) {
    return <p className="pl2-muted" role="status">
      Balance trend unavailable right now.</p>
  }
  if (buckets.length < 2) {
    return <EmptyState title="Not enough data yet"
      hint="Appears after two periods." />
  }
  const values = buckets.flatMap((b) => SERIES.map((s) => b[s.key]))
  const min = Math.min(0, ...values)
  const max = Math.max(...values)
  const span = max - min || 1
  const W = 320; const H = 110; const pad = 8
  const x = (i: number) => pad + (i / (buckets.length - 1)) * (W - pad * 2)
  const y = (v: number) => H - pad - ((v - min) / span) * (H - pad * 2)
  const selIdx = selected ?? buckets.length - 1
  const sel = buckets[selIdx]
  return (
    <div>
      <svg className="pl2-lines" viewBox={`0 0 ${W} ${H}`} role="img"
        aria-label={`Balance, assets and debt over ${buckets.length} periods. Latest balance ${idr(sel.available)}, assets ${idr(sel.total_assets)}, debt ${idr(sel.debt)}`}>
        {SERIES.map((s) => (
          <polyline key={s.key} className={s.cls} fill="none" strokeWidth="2.5"
            points={buckets.map((b, i) => `${x(i)},${y(b[s.key])}`).join(' ')} />
        ))}
        {SERIES.map((s) => (
          <circle key={s.key} className={s.cls} cx={x(selIdx)}
            cy={y(sel[s.key])} r="4" />
        ))}
      </svg>
      <div className="pl2-chips" role="group" aria-label="Trend period">
        {buckets.map((b, i) => (
          <button key={b.key} type="button" aria-pressed={i === selIdx}
            className={i === selIdx ? 'is-selected' : ''}
            onClick={() => setSelected(i)}>{b.short_label}</button>
        ))}
      </div>
      <div className="pl2-detail" aria-live="polite">
        <strong>{sel.label}{sel.is_partial ? ' · in progress' : ''}</strong>
        {SERIES.map((s) => (
          <span key={s.key}>
            <span className={`pl2-dot ${s.cls}-dot`} aria-hidden="true" />
            {s.label} <strong>{idr(sel[s.key])}</strong>
          </span>
        ))}
      </div>
      <p className="pl2-muted">IDR only; other currencies stay separate,
        never converted. Latest balance {compactIdr(sel.available)}.</p>
    </div>
  )
}

function InsightCard({ title, label, children }: {
  title: string; label: string; children: ReactNode
}) {
  const [open, setOpen] = useState(true)
  return (
    <section className="pl2-card" aria-label={label}>
      <button type="button" className="pl-home-collapse-head"
        aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="pl-home-collapse-title">{title}</span>
        <span className="pl-home-collapse-action">
          {open ? 'Close \u25be' : 'Open \u25b8'}</span>
      </button>
      {open && <div className="pl-home-collapse-body">{children}</div>}
    </section>
  )
}

export default function InsightV2({ initData, comparison, trend }: {
  initData: string
  comparison?: PeriodComparison | null
  trend?: AccountTrend | null
}) {
  const [data, setData] = useState<PeriodComparison | null>(
    comparison ?? null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (comparison !== undefined) return
    let live = true
    getPeriodComparison(initData)
      .then((d) => { if (live) setData(d) })
      .catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [initData, comparison])
  return (
    <div className="pl2-budget-tab">
      <InsightCard title="In vs out per period" label="Income versus expense">
        {failed
          ? <p className="pl2-muted" role="status">
              Insight unavailable.</p>
          : !data
            ? <p className="pl2-muted" role="status">Loading…</p>
            : <InOutBars data={data} />}
      </InsightCard>
      <InsightCard title="Vs last period, same day" label="Same day comparison">
        {failed
          ? <p className="pl2-muted" role="status">Comparison unavailable.</p>
          : !data
            ? <p className="pl2-muted" role="status">Loading…</p>
            : <DayN data={data} />}
      </InsightCard>
      <InsightCard title="Balance · assets · debt" label="Balance assets debt trend">
        <BalanceTrend initData={initData} trend={trend} />
      </InsightCard>
    </div>
  )
}
