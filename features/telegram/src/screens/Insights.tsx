import { useEffect, useRef, useState } from 'react'
import {
  getAccountTrend, getCashflow, getExpenseByCategory,
  type AccountTrend, type AccountTrendRange, type BudgetHealth,
  type CashflowBucket, type CashflowPeriod,
  type ExpenseByCategory, type ExpenseCategoryMode,
  type MiniAppSummary,
} from '../api'
import {
  CHART_COLORS, StackLegend, StackedMonthlyBars, SummaryStrip,
} from '../StackedChart'
import { idr, isMasked, money } from '../privacy'
import { Bar, Button, Card, EmptyState, Pill, Segmented } from '../components/primitives'
import {
  areaPath, budgetUtilization, compactIdr, expenseBreakdown,
  expenseCycleDelta, fmtPct, labelEvery, linePath, momInsight,
  savingsProgress, signedPct, yDomain, zeroY,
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

type Series = { name: string; values: (number | null)[]
                color: string; dash?: string; area?: boolean }
type ChartBucket = {
  label: string; shortLabel?: string; is_partial?: boolean
  /** Balance-correction / seeding annotation marker (†). */
  annotated?: boolean
}

function MultiLine({ buckets, series, title, selected, onSelect }: {
  buckets: ChartBucket[]; series: Series[]; title: string
  selected: number | null; onSelect: (i: number) => void
}) {
  const W = 340, H = 150, top = 8, bottom = 22
  const plotH = H - top - bottom
  const domain = yDomain(series.map((s) => s.values
    .filter((v): v is number => v !== null)))
  const zy = top + zeroY(plotH, domain)
  const every = labelEvery(buckets.length)
  // Thin x labels so they never collide; last always labelled,
  // dropping the nearest earlier label when it would touch it.
  const labelled = new Set<number>()
  for (let i = 0; i < buckets.length; i += every) labelled.add(i)
  const lastIdx = buckets.length - 1
  if (lastIdx >= 0 && !labelled.has(lastIdx)) {
    for (let i = lastIdx - 1; i > lastIdx - every && i >= 0; i--) {
      labelled.delete(i)
    }
    labelled.add(lastIdx)
  }
  const summary = series.map((s) => {
    const known = s.values.filter((v): v is number => v !== null)
    return `${s.name} latest ${idr(known[known.length - 1] ?? 0)}`
  }).join(', ')
  const xAt = (i: number) => buckets.length === 1 ? W / 2
    : 34 + (i / (buckets.length - 1)) * (W - 68)
  const yAt = (v: number) => top + plotH
    - ((v - domain.min) / (domain.max - domain.min || 1)) * plotH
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
        // Null values are honest gaps (e.g. account not opened
        // yet): the line breaks instead of dipping to fake zero.
        const segments: { x: number; y: number }[][] = []
        let current: { x: number; y: number }[] = []
        s.values.forEach((v, i) => {
          if (v === null) {
            if (current.length) segments.push(current)
            current = []
          } else {
            current.push({ x: xAt(i), y: yAt(v) })
          }
        })
        if (current.length) segments.push(current)
        const flat = segments.flat()
        return (
          <g key={s.name}>
            {s.area && segments.length === 1 && (
              <path d={areaPath(flat, zy)} fill={s.color} opacity=".16" />)}
            {segments.map((pts, i) => (
              <path key={i} d={linePath(pts)} fill="none"
                stroke={s.color} strokeWidth="2.5"
                strokeDasharray={s.dash} strokeLinejoin="round"
                strokeLinecap="round" />
            ))}
            {s.values.map((v, i) => v === null ? null : (
              <circle key={i} cx={xAt(i)} cy={yAt(v)}
                r={selected === i ? 5 : 3} fill={s.color}
                stroke="var(--surface)" strokeWidth="1.2" />
            ))}
          </g>
        )
      })}
      {buckets.map((b, i) => b.annotated
        && !buckets.slice(Math.max(0, i - 2), i)
          .some((prev) => prev.annotated) ? (
          <text key={`ann-${i}`} x={xAt(i)} y={top + 10}
            textAnchor="middle" fontSize="12" fill="currentColor"
            opacity=".75">†</text>
        ) : null)}
      {buckets.map((b, i) => {
        const x = xAt(i)
        const w = (W - 68) / Math.max(1, buckets.length - 1)
        const detail = series.map((s) => {
          const v = s.values[i]
          return v === null || v === undefined
            ? `${s.name} not tracked yet`
            : `${s.name} ${idr(v)}`
        }).join(', ')
        return (
          <g key={`${b.label}-${i}`}>
            <rect x={x - w / 2} y={0} width={w} height={H}
              fill={selected === i ? 'currentColor' : 'transparent'}
              opacity={selected === i ? 0.08 : 1}
              style={{ cursor: 'pointer' }}
              onClick={() => onSelect(i)}>
              <title>{b.label}: {detail}</title>
            </rect>
            {labelled.has(i) && (
              <text x={x} y={H - 6} textAnchor="middle" fontSize="11"
                fill="currentColor" opacity=".7">
                {b.shortLabel ?? shortLabel(b.label)}
                {b.is_partial ? '*' : ''}{b.annotated ? '†' : ''}</text>)}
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

/** Expense stacked by parent category with Cycle/Month toggle
 *  (29 Dec 2026). Cycle (default) buckets by assigned budget
 *  period, aligned with budget ceilings; Month buckets by
 *  calendar tx_date. Top 5 + Other from the read-only endpoint.
 *  EXPENSE items only; transfers never count. The average divides
 *  by active buckets only and says so. Older backends 404 ->
 *  honest error + retry, never invented bars. */
function ExpenseStackCard({ initData }: { initData: string }) {
  const [mode, setMode] = useState<ExpenseCategoryMode>('cycle')
  const [cache, setCache] = useState<
    Partial<Record<ExpenseCategoryMode, ExpenseByCategory>>>({})
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [sel, setSel] = useState<number | null>(null)
  const data = cache[mode] ?? null
  const unit = mode === 'cycle' ? 'cycle' : 'month'

  useEffect(() => {
    if (cache[mode]) return
    let live = true
    getExpenseByCategory(initData, mode)
      .then((r) => {
        if (live) { setCache((c) => ({ ...c, [mode]: r })); setError('') }
      })
      .catch((e: unknown) => {
        if (live) setError(e instanceof Error ? e.message
          : 'Expense by category is unavailable.')
      })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initData, mode, attempt])

  const colorOf = (name: string) => {
    const i = data?.categories.findIndex((c) => c.name === name) ?? -1
    return CHART_COLORS[Math.min(Math.max(i, 0), 5)]
  }
  const buckets = (data?.buckets ?? []).map((b) => ({
    key: b.key, label: b.label, shortLabel: b.short_label,
    total: b.total, isPartial: b.is_partial,
    segments: b.segments.map((seg) => ({
      name: seg.name, amount: seg.amount, color: colorOf(seg.name),
    })),
  }))
  const peak = buckets.reduce<typeof buckets[number] | null>(
    (best, b) => (!best || b.total > best.total ? b : best), null)
  const top = data?.categories[0]
  const selected = sel !== null ? buckets[sel] : null
  const delta = mode === 'cycle' && data
    ? expenseCycleDelta(data.buckets) : null

  return (
    <Card title="Expense by category">
      <div className="pl-ins-controls">
        <Segmented ariaLabel="Expense grouping" value={mode}
          onChange={(m) => { setMode(m); setSel(null); setError('') }}
          options={[{ id: 'cycle', label: 'Cycle' },
                    { id: 'month', label: 'Month' }]} />
      </div>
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
        <EmptyState icon="📭"
          title={`No expense in these ${unit}s yet.`}
          hint="Stacked category bars appear after expense transactions are recorded. Transfers never count." />)}
      {data && data.total > 0 && (<>
        <SummaryStrip label="Expense by category summary" items={[
          <><strong>{idr(data.total)}</strong> · {data.bucket_count}{' '}
            {unit}s</>,
          <><strong>{idr(data.avg_per_active_bucket)}</strong>{' '}
            avg / active {unit} (n={data.active_buckets})</>,
          ...(peak ? [<>Peak <strong>{peak.shortLabel}</strong>{' '}
            {idr(peak.total)}</>] : []),
          ...(top ? [<>Top <strong>{top.name}</strong>{' '}
            {fmtPct((top.total / data.total) * 100)}</>] : []),
        ]} />
        <StackedMonthlyBars months={buckets} selected={sel}
          onSelect={setSel}
          ariaLabel={`Expense by category by ${unit}, total ${idr(data.total)}. Tap a ${unit} for values; data table below.`} />
        <StackLegend items={data.categories.map((c) => ({
          name: c.name, color: colorOf(c.name),
          detail: `${idr(c.total)} · ${fmtPct((c.total / data.total) * 100)}`,
        }))} />
        {selected ? (
          <p className="pl-stack-tooltip" aria-live="polite">
            <strong>{selected.label}
              {selected.isPartial ? ' (so far)' : ''}</strong>
            {' · total '}<strong>{idr(selected.total)}</strong>
            {selected.segments.filter((seg) => seg.amount > 0)
              .map((seg) => (
                <span key={seg.name}> · {seg.name} {idr(seg.amount)}</span>
              ))}
          </p>
        ) : (
          <p className="pl-ins-hint">
            Tap a {unit} for its category values. * = {unit} so far.
            {mode === 'cycle'
              ? ' Bucketed by assigned budget cycle, aligned with ceilings.'
              : ' Bucketed by calendar month of the transaction date.'}
            {' '}Parent categories, top 5 + Other; transfers excluded.
          </p>
        )}
        {delta?.kind === 'ready' && (
          <p className="pl-ins-insight">
            {delta.label} vs previous full cycle:{' '}
            {signedPct(delta.pct)} expense.
          </p>
        )}
        {delta?.kind === 'insufficient' && (
          <p className="pl-ins-hint">
            Cycle delta needs 3 full cycles ({delta.fullCycles} so
            far). No trend is claimed yet.
          </p>
        )}
        <DataTable caption={`expense by category by ${unit}`}
          head={[mode === 'cycle' ? 'Cycle' : 'Month',
                 ...data.categories.map((c) => c.name), 'Total']}
          rows={data.buckets.map((b) => [
            b.label + (b.is_partial ? ' *' : ''),
            ...b.segments.map((seg) => idr(seg.amount)),
            idr(b.total),
          ])} />
      </>)}
    </Card>
  )
}

type BalanceMetric = 'available' | 'total_assets' | 'debt'
const BALANCE_METRICS: { id: BalanceMetric; label: string
                         color: string }[] = [
  { id: 'available', label: 'Available', color: 'var(--chart-pos)' },
  { id: 'total_assets', label: 'Total assets',
    color: 'var(--chart-1)' },
  { id: 'debt', label: 'Debt', color: 'var(--chart-neg)' },
]

/** Balance trend (29 Dec 2026): Available / Total assets / Debt
 *  as distinct IDR series reconstructed server-side from opening
 *  balances + movements. 30 daily snapshots or cycle-end
 *  snapshots for the last 6 cycles, plus one optional account
 *  line. Buckets containing balance corrections are marked †:
 *  seeding/recorded balance, not growth. Non-IDR accounts are
 *  excluded from IDR totals and labelled; a selected non-IDR
 *  account shows native units in tooltip/table and is never
 *  plotted on the IDR axis (no invented FX). */
function BalanceTrendCard({ initData }: { initData: string }) {
  const [metric, setMetric] = useState<BalanceMetric>('available')
  const [range, setRange] = useState<AccountTrendRange>('30d')
  const [accountId, setAccountId] = useState<number | null>(null)
  const [cache, setCache] = useState<Record<string, AccountTrend>>({})
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [sel, setSel] = useState<number | null>(null)
  const cacheKey = `${range}:${accountId ?? ''}`
  const data = cache[cacheKey] ?? null
  const accounts = data?.accounts
    ?? Object.values(cache)[0]?.accounts ?? []
  const selectedAccount = data?.selected_account ?? null

  useEffect(() => {
    if (cache[cacheKey]) return
    let live = true
    getAccountTrend(initData, range, accountId)
      .then((r) => {
        if (live) {
          setCache((c) => ({ ...c, [cacheKey]: r })); setError('')
        }
      })
      .catch((e: unknown) => {
        if (live) setError(e instanceof Error ? e.message
          : 'Balance trend is unavailable.')
      })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initData, cacheKey, attempt])

  const metricMeta = BALANCE_METRICS.find((m) => m.id === metric)!
  const buckets = data?.buckets ?? []
  const latest = buckets[buckets.length - 1]
  const corrections = buckets.reduce(
    (a, b) => a + b.balance_corrections, 0)
  const accountIsIdr = selectedAccount?.currency === 'IDR'
  const series: Series[] = [
    { name: metricMeta.label, color: metricMeta.color,
      area: metric === 'available',
      values: buckets.map((b) => b[metric]) },
    ...(selectedAccount && accountIsIdr ? [{
      name: selectedAccount.name, color: 'var(--chart-2)',
      dash: '6 3', values: buckets.map((b) => b.account_balance),
    }] : []),
  ]
  const selected = sel !== null ? buckets[sel] ?? null : null

  return (
    <Card title="Balance trend">
      <div className="pl-ins-controls">
        <Segmented ariaLabel="Balance metric" value={metric}
          onChange={(m) => { setMetric(m); setSel(null) }}
          options={BALANCE_METRICS.map(
            ({ id, label }) => ({ id, label }))} />
        <Segmented ariaLabel="Balance range" value={range}
          onChange={(r) => { setRange(r); setSel(null); setError('') }}
          options={[{ id: '30d', label: '30 days' },
                    { id: 'cycles', label: '6 cycles' }]} />
      </div>
      {!data && !error && (
        <div className="pl-state" role="status" aria-busy="true">
          Loading balance trend…</div>)}
      {error && (
        <div className="pl-state pl-state-error" role="alert">
          <p>Balance trend unavailable ({error}). Needs the updated
            backend; nothing is estimated.</p>
          <Button variant="secondary"
            onClick={() => { setError(''); setAttempt((a) => a + 1) }}>
            ↻ Retry</Button>
        </div>)}
      {data && buckets.length === 0 && (
        <EmptyState icon="📭" title="No balance history yet."
          hint="Cycle-end snapshots appear once a budget cycle has started." />)}
      {data && buckets.length > 0 && (<>
        <SummaryStrip label="Balance trend summary" items={[
          <>Latest {metricMeta.label.toLowerCase()}{' '}
            <strong>{idr(latest[metric])}</strong></>,
          <>{range === '30d' ? '30 daily snapshots'
              : `${buckets.length} cycle-end snapshots`}</>,
          ...(corrections > 0
            ? [<>† {corrections} balance correction
                {corrections === 1 ? '' : 's'} in window</>] : []),
        ]} />
        <p className="pl-ins-legend">
          <span className="pl-ins-key" aria-hidden="true"
            style={{ borderTopColor: metricMeta.color }} />{' '}
          {metricMeta.label} (IDR)
          {selectedAccount && accountIsIdr && (<>
            {' · '}<span className="pl-ins-key pl-ins-key-expense"
              aria-hidden="true"
              style={{ borderTopColor: 'var(--chart-2)' }} />{' '}
            {selectedAccount.name} (dashed)
          </>)}
        </p>
        <MultiLine
          buckets={buckets.map((b) => ({
            label: b.label, shortLabel: b.short_label,
            is_partial: b.is_partial,
            annotated: b.balance_corrections > 0,
          }))}
          series={series}
          title={`Balance trend, ${metricMeta.label}, ${range === '30d' ? 'last 30 days' : 'last 6 cycles'}`}
          selected={sel} onSelect={setSel} />
        {selected ? (
          <p className="pl-ins-tooltip" aria-live="polite">
            <strong>{selected.label}
              {selected.is_partial ? ' (so far)' : ''}</strong>
            {' · '}{metricMeta.label}{' '}
            <strong>{idr(selected[metric])}</strong>
            {selectedAccount && (
              <> · {selectedAccount.name}{' '}
                {selected.account_balance === null
                  ? 'not tracked yet'
                  : money(selected.account_balance,
                          selectedAccount.currency)}</>
            )}
            {selected.balance_corrections > 0 && (
              <> · † {selected.balance_corrections} balance
                correction{selected.balance_corrections === 1
                  ? '' : 's'} — recorded balance, not growth</>
            )}
          </p>
        ) : (
          <p className="pl-ins-hint">
            Tap a point for its values. * = period so far.
            {corrections > 0 && (
              <> † = balance correction(s) recorded in that bucket:
                seeding/recorded balance, not growth.</>
            )}
          </p>
        )}
        <label className="pl-ins-picker">
          <span>One account (optional line)</span>
          <select aria-label="Account line"
            value={accountId ?? ''}
            onChange={(e) => {
              setAccountId(e.target.value
                ? Number(e.target.value) : null)
              setSel(null); setError('')
            }}>
            <option value="">No account line</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency}
                {a.kind === 'LIABILITY' ? ', debt' : ''}
                {a.reserved ? ', reserved' : ''})
              </option>
            ))}
          </select>
        </label>
        {selectedAccount && !accountIsIdr && (
          <p className="pl-ins-hint">
            {selectedAccount.name} is a {selectedAccount.currency}{' '}
            account: shown in native {selectedAccount.currency} in
            the tooltip and table, not plotted on the IDR axis
            (FX MISSING — no conversion invented).
          </p>
        )}
        <p className="pl-ins-hint">
          Available = liquid IDR (reserved/investment excluded).
          Total assets includes reserved + investment IDR. Debt is
          separate: liabilities + reimbursement payable.
          {data.excluded_currencies.length > 0 && (
            <> {data.excluded_currencies
              .map((e) => e.currency).join(', ')} accounts are
              excluded from IDR totals.</>
          )}
        </p>
        <DataTable caption="balance trend"
          head={['Bucket', 'Available', 'Total assets', 'Debt',
                 ...(selectedAccount
                   ? [`${selectedAccount.name} (${selectedAccount.currency})`]
                   : []),
                 'Corrections']}
          rows={buckets.map((b) => [
            b.label + (b.is_partial ? ' *' : '')
              + (b.balance_corrections > 0 ? ' †' : ''),
            idr(b.available), idr(b.total_assets), idr(b.debt),
            ...(selectedAccount
              ? [b.account_balance === null
                  ? '—'
                  : money(b.account_balance,
                          selectedAccount.currency)]
              : []),
            String(b.balance_corrections),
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
    <BalanceTrendCard initData={initData} />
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
