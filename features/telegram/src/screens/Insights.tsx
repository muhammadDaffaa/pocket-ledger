import { useEffect, useRef, useState } from 'react'
import {
  getCashflow, getExpenseByCategory, type BudgetHealth,
  type CashflowBucket, type CashflowPeriod,
  type ExpenseByCategory, type MiniAppSummary,
} from '../api'
import {
  CHART_COLORS, StackLegend, StackedMonthlyBars, SummaryStrip,
} from '../StackedChart'
import { idr, isMasked } from '../privacy'
import { Bar, Button, Card, EmptyState, Pill, Segmented } from '../components/primitives'
import {
  areaPath, budgetUtilization, compactIdr, expenseBreakdown, fmtPct,
  labelEvery, linePath, momInsight, savingsProgress, scalePoints,
  signedPct, yDomain, zeroY,
} from './insights/chartMath'
import {
  BudgetAllocationDiagram, HouseholdDiagram, MonthlyFlowDiagram,
} from './insights/Diagrams'
import './insights/insights.css'

// Insights (V2.2 Phase D): lazy page behind a Home entry card, so
// the 5-tab pattern and initial chunk are untouched. Hand-rolled
// SVG/CSS only. 6m seeds from the summary payload; other periods
// use the additive read-only /insights/cashflow endpoint.

const PERIODS: { id: CashflowPeriod; label: string }[] = [
  { id: '7d', label: '7D' }, { id: '30d', label: '30D' },
  { id: '3m', label: '3M' }, { id: '6m', label: '6M' },
  { id: '12m', label: '12M' },
]

const axisMoney = (n: number) => (isMasked() ? 'Rp••••••' : compactIdr(n))
const shortLabel = (label: string) =>
  label.replace(/ \d{4}$/, '').slice(0, 6)

type Series = { name: string; values: number[]; color: string
                dash?: string; area?: boolean }

function MultiLine({ buckets, series, title, selected, onSelect }: {
  buckets: CashflowBucket[]; series: Series[]; title: string
  selected: number | null; onSelect: (i: number) => void
}) {
  const W = 340, H = 150, top = 8, bottom = 22
  const plotH = H - top - bottom
  const domain = yDomain(series.map((s) => s.values))
  const zy = top + zeroY(plotH, domain)
  const every = labelEvery(buckets.length)
  const summary = series.map((s) => {
    const last = s.values[s.values.length - 1] ?? 0
    return `${s.name} latest ${idr(last)}`
  }).join(', ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="pl-ins-chart" role="img"
      aria-label={`${title}. ${buckets.length} periods from `
        + `${buckets[0]?.label ?? ''} to `
        + `${buckets[buckets.length - 1]?.label ?? ''}. ${summary}. `
        + 'Tap a point for values; data table below.'}>
      <text x="2" y={top + 8} fontSize="11" fill="currentColor" opacity=".65">
        {axisMoney(domain.max)}</text>
      <text x="2" y={zy - 3} fontSize="11" fill="currentColor" opacity=".65">
        {axisMoney(0)}</text>
      {domain.min < 0 && (
        <text x="2" y={top + plotH} fontSize="11" fill="currentColor" opacity=".65">
          {axisMoney(domain.min)}</text>)}
      <line x1="34" y1={top} x2={W - 34} y2={top} stroke="currentColor" opacity=".12" strokeDasharray="3 4" />
      <line x1="34" y1={top + plotH} x2={W - 34} y2={top + plotH} stroke="currentColor" opacity=".12" strokeDasharray="3 4" />
      <line x1="0" y1={zy} x2={W} y2={zy} stroke="currentColor" opacity=".3" />
      {series.map((s) => {
        const pts = scalePoints(s.values, W, plotH, domain, 34)
          .map((p) => ({ x: p.x, y: p.y + top }))
        return (
          <g key={s.name}>
            {s.area && <path d={areaPath(pts, zy)} fill={s.color} opacity=".16" />}
            <path d={linePath(pts)} fill="none" stroke={s.color}
              strokeWidth="2.5" strokeDasharray={s.dash}
              strokeLinejoin="round" strokeLinecap="round" />
            {pts.map((p, i) => (
              <circle key={i} cx={p.x} cy={p.y}
                r={selected === i ? 5 : 3} fill={s.color}
                stroke="var(--surface)" strokeWidth="1.2" />
            ))}
          </g>
        )
      })}
      {buckets.map((b, i) => {
        const x = buckets.length === 1 ? W / 2
          : 34 + (i / (buckets.length - 1)) * (W - 68)
        const w = (W - 68) / Math.max(1, buckets.length - 1)
        return (
          <g key={`${b.label}-${i}`}>
            <rect x={x - w / 2} y={0} width={w} height={H}
              fill={selected === i ? 'currentColor' : 'transparent'}
              opacity={selected === i ? 0.08 : 1}
              style={{ cursor: 'pointer' }}
              onClick={() => onSelect(i)}>
              <title>{b.label}: income {idr(b.income)}, expense{' '}
                {idr(b.expense)}, net {idr(b.net)}</title>
            </rect>
            {(i % every === 0 || i === buckets.length - 1) && (
              <text x={x} y={H - 6} textAnchor="middle" fontSize="11"
                fill="currentColor" opacity=".7">
                {shortLabel(b.label)}{b.is_partial ? '*' : ''}</text>)}
          </g>
        )
      })}
    </svg>
  )
}

function DataTable({ caption, head, rows }: {
  caption: string; head: string[]; rows: string[][]
}) {
  return (
    <details className="pl-ins-details">
      <summary>Data table — {caption}</summary>
      <div className="pl-ins-tablewrap">
        <table className="pl-ins-table">
          <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>{r.map((c, j) => j === 0
                ? <th key={j} scope="row">{c}</th>
                : <td key={j}>{c}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}

function Tooltip({ bucket }: { bucket: CashflowBucket | null }) {
  if (!bucket) {
    return <p className="pl-ins-hint">Tap a point for its values.</p>
  }
  return (
    <p className="pl-ins-tooltip" aria-live="polite">
      <strong>{bucket.label}{bucket.is_partial ? ' (so far)' : ''}</strong>
      {' · '}Income {idr(bucket.income)} · Expense {idr(bucket.expense)}
      {' · '}Net <strong className={bucket.net < 0 ? 'pl-neg' : 'pl-pos'}>
        {idr(bucket.net)}</strong>
    </p>
  )
}

const cashflowSeries = (b: CashflowBucket[]): Series[] => [
  { name: 'Income', values: b.map((x) => x.income), color: 'var(--chart-pos)' },
  { name: 'Expense', values: b.map((x) => x.expense),
    color: 'var(--chart-neg)', dash: '6 3' },
  { name: 'Net', values: b.map((x) => x.net),
    color: 'var(--chart-warn)', dash: '2 3' },
]

/** Monthly expense stacked by parent category (chart upgrade,
 *  28 Dec 2026): top 5 + Other from the additive read-only
 *  endpoint. EXPENSE items only; transfers never count. Older
 *  backends 404 -> honest error + retry, never invented bars. */
function ExpenseStackCard({ initData }: { initData: string }) {
  const [data, setData] = useState<ExpenseByCategory | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [sel, setSel] = useState<number | null>(null)

  useEffect(() => {
    let live = true
    getExpenseByCategory(initData, 12)
      .then((r) => { if (live) { setData(r); setError('') } })
      .catch((e: unknown) => {
        if (live) setError(e instanceof Error ? e.message
          : 'Expense by category is unavailable.')
      })
    return () => { live = false }
  }, [initData, attempt])

  const colorOf = (name: string) => {
    const i = data?.categories.findIndex((c) => c.name === name) ?? -1
    return CHART_COLORS[Math.min(Math.max(i, 0), 5)]
  }
  const months = (data?.buckets ?? []).map((b) => ({
    key: b.month, label: b.label,
    shortLabel: b.label.slice(0, 3), total: b.total,
    isPartial: b.is_partial,
    segments: b.segments.map((s) => ({
      name: s.name, amount: s.amount, color: colorOf(s.name),
    })),
  }))
  const peak = months.reduce<typeof months[number] | null>(
    (best, m) => (!best || m.total > best.total ? m : best), null)
  const top = data?.categories[0]
  const selected = sel !== null ? months[sel] : null

  return (
    <Card title="Monthly expense by category">
      {!data && !error && (
        <div className="pl-state" role="status" aria-busy="true">
          Loading expense by category…</div>)}
      {error && (
        <div className="pl-state pl-state-error" role="alert">
          <p>Expense by category unavailable ({error}). Needs the
            updated backend; nothing is estimated.</p>
          <Button variant="secondary"
            onClick={() => { setError(''); setAttempt((a) => a + 1) }}>
            ↻ Retry</Button>
        </div>)}
      {data && data.total === 0 && (
        <EmptyState icon="📭" title="No expense in the last 12 months yet."
          hint="Stacked category bars appear after expense transactions are recorded. Transfers never count." />)}
      {data && data.total > 0 && (<>
        <SummaryStrip label="Expense by category summary" items={[
          <><strong>{idr(data.total)}</strong> · 12 months</>,
          <><strong>{idr(Math.round(data.total / 12))}</strong> avg / month</>,
          ...(peak ? [<>Peak <strong>{peak.shortLabel}</strong>{' '}
            {idr(peak.total)}</>] : []),
          ...(top ? [<>Top <strong>{top.name}</strong>{' '}
            {fmtPct((top.total / data.total) * 100)}</>] : []),
        ]} />
        <StackedMonthlyBars months={months} selected={sel}
          onSelect={setSel}
          ariaLabel={`Monthly expense by category, last 12 months, total ${idr(data.total)}. Tap a month for values; data table below.`} />
        <StackLegend items={data.categories.map((c) => ({
          name: c.name, color: colorOf(c.name),
          detail: `${idr(c.total)} · ${fmtPct((c.total / data.total) * 100)}`,
        }))} />
        {selected ? (
          <p className="pl-stack-tooltip" aria-live="polite">
            <strong>{selected.label}
              {selected.isPartial ? ' (so far)' : ''}</strong>
            {' · total '}<strong>{idr(selected.total)}</strong>
            {selected.segments.filter((s) => s.amount > 0)
              .map((s) => (
                <span key={s.name}> · {s.name} {idr(s.amount)}</span>
              ))}
          </p>
        ) : (
          <p className="pl-ins-hint">
            Tap a month for its category values. * = month so far.
            Parent categories, top 5 + Other; transfers excluded.
          </p>
        )}
        <DataTable caption="monthly expense by category"
          head={['Month', ...data.categories.map((c) => c.name), 'Total']}
          rows={data.buckets.map((b) => [
            b.label + (b.is_partial ? ' *' : ''),
            ...b.segments.map((s) => idr(s.amount)),
            idr(b.total),
          ])} />
      </>)}
    </Card>
  )
}

export default function Insights({ data, initData, activeBudget, onBack }: {
  data: MiniAppSummary; initData: string
  activeBudget: BudgetHealth | null; onBack: () => void
}) {
  const seed: CashflowBucket[] = data.monthly.map((m) => ({
    label: m.label, income: m.income, expense: m.expense,
    net: m.surplus, is_partial: m.is_partial,
  }))
  const [period, setPeriod] = useState<CashflowPeriod>('6m')
  const [cache, setCache] = useState<Partial<Record<CashflowPeriod, CashflowBucket[]>>>(
    { '6m': seed })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selFlow, setSelFlow] = useState<number | null>(null)
  const [selMonth, setSelMonth] = useState<number | null>(null)
  const reqRef = useRef(0)

  const load = (p: CashflowPeriod) => {
    if (cache[p]) return
    const req = ++reqRef.current
    setLoading(true); setError('')
    getCashflow(initData, p)
      .then((buckets) => {
        if (reqRef.current !== req) return
        setCache((c) => ({ ...c, [p]: buckets }))
      })
      .catch((e: unknown) => {
        if (reqRef.current !== req) return
        setError(e instanceof Error ? e.message
          : 'Cash flow for this period is unavailable.')
      })
      .finally(() => { if (reqRef.current === req) setLoading(false) })
  }
  const pick = (p: CashflowPeriod) => {
    setPeriod(p); setSelFlow(null); setError(''); load(p)
  }

  const buckets = cache[period] ?? []
  const monthly = cache['6m'] ?? seed
  const insight = momInsight(monthly)
  const breakdown = expenseBreakdown(activeBudget)
  const maxExpense = Math.max(1, ...breakdown.rows.map((r) => r.amount))
  const budgetRows = budgetUtilization(activeBudget)
  const savings = savingsProgress(data.goals)
  const flowEmpty = buckets.length === 0
    || buckets.every((b) => !b.income && !b.expense)
  const totalIncome = buckets.reduce((a, b) => a + b.income, 0)
  const totalExpense = buckets.reduce((a, b) => a + b.expense, 0)
  const totalNet = buckets.reduce((a, b) => a + b.net, 0)

  return (<>
    <button type="button" className="pl-btn pl-btn-secondary pl-page-back"
      onClick={onBack}>⬅️ Back to Home</button>
    <h2 className="pl-ins-title">📊 Insights</h2>
    <p className="pl-ins-hint">
      Transfers are never counted as income or expense.
      {' '}<span aria-hidden="true">*</span> = period so far, not complete.
    </p>

    <div className="pl-dash-stats" aria-label="Income and expense totals for selected period">
      <section className="pl-dash-stat">
        <p className="pl-dash-stat-label">Total income · {period}</p>
        <strong className="pl-dash-stat-value">{idr(totalIncome)}</strong>
        {insight.kind === 'ready' && insight.incomePct !== null
          ? <Pill tone={insight.incomePct >= 0 ? 'pos' : 'neg'}>↗ {signedPct(insight.incomePct)} vs prev full month</Pill>
          : <p className="pl-dash-stat-sub">Delta after 3 full months ({insight.fullMonths} so far)</p>}
      </section>
      <section className="pl-dash-stat">
        <p className="pl-dash-stat-label">Total expense · {period}</p>
        <strong className="pl-dash-stat-value">{idr(totalExpense)}</strong>
        {insight.kind === 'ready' && insight.expensePct !== null
          ? <Pill tone={insight.expensePct <= 0 ? 'pos' : 'neg'}>↗ {signedPct(insight.expensePct)} vs prev full month</Pill>
          : <p className="pl-dash-stat-sub">Transfers excluded</p>}
      </section>
    </div>

    <ExpenseStackCard initData={initData} />
    <HouseholdDiagram data={data} activeBudget={activeBudget} />
    <MonthlyFlowDiagram data={data} initData={initData} />
    <BudgetAllocationDiagram activeBudget={activeBudget} />

    <Card title="Cash flow trend">
      <Segmented ariaLabel="Cash flow period" value={period} onChange={pick}
        options={PERIODS} />
      {loading && <div className="pl-state" role="status" aria-busy="true">
        Loading {period}…</div>}
      {!loading && error && (
        <div className="pl-state pl-state-error" role="alert">
          <p>{error}</p>
          <Button variant="secondary" onClick={() => load(period)}>↻ Retry</Button>
        </div>)}
      {!loading && !error && flowEmpty && (
        <EmptyState icon="📭" title="No cash flow in this period yet."
          hint="Income and expense appear after transactions are recorded." />)}
      {!loading && !error && !flowEmpty && (<>
        <div className="pl-dash-strip" aria-label="Cash flow summary">
          <span>● <strong>{idr(totalIncome)}</strong> income</span>
          <span className="sep" aria-hidden="true">|</span>
          <span><strong>{idr(totalExpense)}</strong> expense</span>
          <span className="sep" aria-hidden="true">|</span>
          <span>Net <strong className={totalNet < 0 ? 'pl-neg' : 'pl-pos'}>{idr(totalNet)}</strong></span>
          <span className="sep" aria-hidden="true">|</span>
          <span><strong>{idr(buckets.length ? Math.round(totalNet / buckets.length) : 0)}</strong> avg net / period</span>
        </div>
        <p className="pl-ins-legend">
          <span className="pl-ins-key pl-ins-key-income" aria-hidden="true" /> Income (solid)
          {' · '}<span className="pl-ins-key pl-ins-key-expense" aria-hidden="true" /> Expense (dashed)
          {' · '}<span className="pl-ins-key pl-ins-key-net" aria-hidden="true" /> Net (dotted)
        </p>
        <MultiLine buckets={buckets} series={cashflowSeries(buckets)}
          title={`Cash flow trend, ${period}`}
          selected={selFlow} onSelect={setSelFlow} />
        <Tooltip bucket={selFlow !== null ? buckets[selFlow] ?? null : null} />
        <DataTable caption={`cash flow ${period}`}
          head={['Period', 'Income', 'Expense', 'Net']}
          rows={buckets.map((b) => [b.label + (b.is_partial ? ' *' : ''),
            idr(b.income), idr(b.expense), idr(b.net)])} />
      </>)}
      {insight.kind === 'ready' ? (
        <p className="pl-ins-insight">
          {insight.label} vs previous full month: income{' '}
          {signedPct(insight.incomePct)}, expense{' '}
          {signedPct(insight.expensePct)}, net {signedPct(insight.netPct)}.
        </p>
      ) : (
        <p className="pl-ins-hint">
          Month-over-month insight needs 3 full months of data
          {' '}({insight.fullMonths} so far). No trend is claimed yet.
        </p>
      )}
    </Card>

    <Card title="Expense breakdown">
      {breakdown.rows.length === 0 ? (
        <EmptyState icon="📭" title="No budget categories yet."
          hint="Category spending appears once a budget period has categories." />
      ) : (<>
        <p className="pl-ins-hint">
          Current budget period · total expense {idr(breakdown.total)}
        </p>
        {breakdown.rows.map((r) => (
          <div className="pl-ins-row" key={r.id}>
            <div className="pl-ins-row-head">
              <span>{r.name}</span>
              <strong>{idr(r.amount)} · {fmtPct(r.sharePct)} of expense</strong>
            </div>
            <div className="pl-ins-hbar" role="img"
              aria-label={`${r.name} ${idr(r.amount)}, ${fmtPct(r.sharePct)} of total expense`
                + (r.budget > 0
                  ? `, ${fmtPct(r.budgetPct)} of its ${idr(r.budget)} budget`
                  : ', no budget set')}>
              <div className="pl-ins-hbar-fill"
                style={{ transform: `scaleX(${r.amount / maxExpense})` }} />
            </div>
            <p className="pl-ins-hint">
              {r.budget > 0
                ? `${fmtPct(r.budgetPct)} of budget ${idr(r.budget)}`
                : 'No budget set for this category'}
            </p>
          </div>
        ))}
        <DataTable caption="expense breakdown"
          head={['Category', 'Amount', 'Share', 'Budget', 'Of budget']}
          rows={breakdown.rows.map((r) => [r.name, idr(r.amount),
            fmtPct(r.sharePct), r.budget > 0 ? idr(r.budget) : '—',
            fmtPct(r.budgetPct)])} />
      </>)}
    </Card>

    <Card title="Budget utilization">
      {budgetRows.length === 0 ? (
        <EmptyState icon="📭" title="No budget ceilings yet."
          hint="Set ceilings in the Budget tab to track utilization." />
      ) : (<>
        {budgetRows.map((r) => (
          <div className="pl-ins-row" key={r.id}>
            <div className="pl-ins-row-head">
              <span>{r.name}</span>
              {r.over > 0
                ? <Pill tone="neg">over by {idr(r.over)}</Pill>
                : <Pill tone="pos">{idr(r.remaining)} left</Pill>}
            </div>
            <Bar value={r.actual} max={r.allocated} over={r.over > 0}
              label={`${r.name} used ${fmtPct(r.usedPct)} of budget`} />
            <p className="pl-ins-hint">
              Used {idr(r.actual)} of {idr(r.allocated)}
              {' '}({fmtPct(r.usedPct)})
              {r.allocated === 0 ? ' · no ceiling set' : ''}
            </p>
          </div>
        ))}
        <DataTable caption="budget utilization"
          head={['Category', 'Used', 'Budget', 'Remaining', 'Used %']}
          rows={budgetRows.map((r) => [r.name, idr(r.actual),
            idr(r.allocated), idr(r.remaining), fmtPct(r.usedPct)])} />
      </>)}
    </Card>

    <Card title="Monthly trend">
      {monthly.every((b) => !b.income && !b.expense) ? (
        <EmptyState icon="📭" title="No monthly data yet."
          hint="Monthly income, expense and surplus appear after transactions are recorded." />
      ) : (<>
        <p className="pl-ins-legend">
          Income area (solid) · Expense (dashed) · Surplus (dotted), last 6 months
        </p>
        <MultiLine buckets={monthly}
          series={[
            { name: 'Income', values: monthly.map((b) => b.income),
              color: 'var(--chart-pos)', area: true },
            { name: 'Expense', values: monthly.map((b) => b.expense),
              color: 'var(--chart-neg)', dash: '6 3' },
            { name: 'Surplus', values: monthly.map((b) => b.net),
              color: 'var(--chart-warn)', dash: '2 3' },
          ]}
          title="Monthly trend, income expense and surplus"
          selected={selMonth} onSelect={setSelMonth} />
        <Tooltip bucket={selMonth !== null ? monthly[selMonth] ?? null : null} />
        <DataTable caption="monthly trend"
          head={['Month', 'Income', 'Expense', 'Surplus']}
          rows={monthly.map((b) => [b.label + (b.is_partial ? ' *' : ''),
            idr(b.income), idr(b.expense), idr(b.net)])} />
      </>)}
    </Card>

    <Card title="Savings progress">
      {savings.length === 0 ? (
        <EmptyState icon="🎯" title="No savings goals yet."
          hint="Goals created in Settings will show progress here." />
      ) : (<>
        {savings.map((g) => (
          <div className="pl-ins-row" key={g.id}>
            <div className="pl-ins-row-head">
              <span>{g.name}</span>
              <strong>{fmtPct(g.progressPct)}</strong>
            </div>
            <Bar value={g.current} max={g.target}
              label={`${g.name} saved ${fmtPct(g.progressPct)} of target`} />
            <p className="pl-ins-hint">
              Saved {idr(g.current)}
              {g.target > 0
                ? <> of {idr(g.target)} · {idr(g.remaining)} remaining</>
                : ' · no target set'}
            </p>
          </div>
        ))}
        <p className="pl-ins-hint">
          No savings history chart: goal balances are not snapshotted
          over time, so only current progress is shown — no invented trend.
        </p>
        <DataTable caption="savings progress"
          head={['Goal', 'Saved', 'Target', 'Remaining', 'Progress']}
          rows={savings.map((g) => [g.name, idr(g.current),
            g.target > 0 ? idr(g.target) : '—', idr(g.remaining),
            fmtPct(g.progressPct)])} />
      </>)}
    </Card>
  </>)
}
