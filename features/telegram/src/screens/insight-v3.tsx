// Insight v3 (Fase 3, 30 Dec 2026): mockup v3 = spec.
// Segmented Arus | Budget | Utang & target, satu layar satu
// pertanyaan, maks 3 kartu. Satu basis waktu: siklus gajian.
// Budget ber-budget vs belum DIPISAH (perbaikan bug 142%:
// pembilang/pembagi hanya kategori ber-ceiling). Angka dari API
// summary + period-comparison + expense-by-category read-only;
// transfer & bayar utang tidak dihitung keluar server-side.
import { useEffect, useState } from 'react'
import {
  getAccountBreakdown, getAccountTrend, getCashflow, getCustomRange,
  getExpenseByCategory, getPeriodComparison,
  getTransactionHistory, type AccountTrend,
  type AccountBreakdown, type ExpenseByCategory,
  type CashflowBucket, type CustomRange, type MiniAppSummary,
  type PeriodComparison, type TransactionHistoryPage,
} from '../api'
import { idr } from '../privacy'
import { compactIdr } from './beranda-v3'
import { Icon } from '../components/icons'
import { Ring } from '../components/core'
import {
  CategoryChip, ChartLegend, DONUT_COLORS, FlowBars, HeroLeaf, RateBars,
  categoryVisual,
} from '../category-visual'
import { cycleWeeks } from './beranda-v3'
import './insight-v3.css'

type Seg = 'budget' | 'utang'
type Period = PeriodComparison['periods'][number]
const SEGS: { id: Seg; label: string; icon: 'budget' | 'target' }[] = [
  { id: 'budget', label: 'Budget', icon: 'budget' },
  { id: 'utang', label: 'Debt & goals', icon: 'target' },
]

const pct = (v: number, max: number) =>
  max > 0 ? Math.min(100, Math.max(0, (v / max) * 100)) : 0
const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB',
      { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC' })
}

function Bar({ value, max, tone, color }: {
  value: number; max: number; tone: 'g' | 'n' | 'a' | 'w'
  color?: string
}) {
  return (
    <div className="v3-track" aria-hidden="true">
      <i className={`v3-fill v3-fill-${tone}`}
        style={{ width: `${pct(value, max)}%`,
          ...(color ? { background: color } : {}) }} />
    </div>
  )
}

function Row({ label, sub, right, tone, chip }: {
  label: string; sub?: string; right: string; tone?: string
  chip?: boolean
}) {
  return (
    <div className="v3-row">
      {chip && <CategoryChip name={label} size={38} />}
      <span className="v3-row-main"><span>{label}</span>
        {sub && <small>{sub}</small>}</span>
      <b className={tone}>{right}</b>
    </div>
  )
}

/* ---------- Arus ---------- */

function Arus({ initData, data, comparison, categories, selected,
  previous, custom }: {
  initData: string; data: MiniAppSummary
  comparison?: PeriodComparison | null
  categories?: ExpenseByCategory | null
  selected?: Period | null; previous?: Period | null
  custom?: CustomRange | null
}) {
  const [compState, setComp] = useState(comparison ?? null)
  const [catsState, setCats] = useState(categories ?? null)
  // Parent (InsightV3) owns the fetch and passes fresh props;
  // prefer them over the initial snapshot so categories/donut
  // populate when the parent request lands.
  const comp = comparison ?? compState
  const cats = categories ?? catsState
  const [failed, setFailed] = useState(false)
  const [openCat, setOpenCat] = useState<number | null>(null)
  const [catTx, setCatTx] = useState<TransactionHistoryPage | null>(null)
  const [breakdown, setBreakdown] =
    useState<AccountBreakdown | null>(null)
  const [flowBuckets, setFlowBuckets] =
    useState<CashflowBucket[] | null>(null)
  useEffect(() => {
    let live = true
    getCashflow(initData, '30d')
      .then((b) => { if (live) setFlowBuckets(b) })
      .catch(() => { /* aggregate pair bars remain */ })
    return () => { live = false }
  }, [initData])
  useEffect(() => {
    if (!selected || custom) return
    let live = true
    getAccountBreakdown(initData, selected.budget_period_id)
      .then((v) => { if (live) setBreakdown(v) })
      .catch(() => { if (live) setBreakdown(null) })
    return () => { live = false }
  }, [initData, selected?.budget_period_id]) // eslint-disable-line
  useEffect(() => {
    if (comparison !== undefined && categories !== undefined) return
    let live = true
    Promise.allSettled([
      comparison === undefined
        ? getPeriodComparison(initData) : Promise.resolve(comparison),
      categories === undefined
        ? getExpenseByCategory(initData, 'cycle')
        : Promise.resolve(categories),
    ]).then(([c, k]) => {
      if (!live) return
      if (c.status === 'fulfilled') setComp(c.value)
      if (k.status === 'fulfilled') setCats(k.value)
      if (c.status === 'rejected' && k.status === 'rejected') {
        setFailed(true)
      }
    })
    return () => { live = false }
  }, [initData, comparison, categories])

  const cur = custom ? {
      budget_period_id: -1, label: 'Custom', short_label: 'Custom',
      period_start: custom.start, period_end: custom.end,
      is_current: false, is_partial: false,
      income: custom.income, expense: custom.expense,
      net: custom.net, expense_paid: custom.expense_paid,
      debt_repayment: custom.debt_repayment,
      cash_outflow: custom.cash_outflow,
      repayments: custom.repayments }
    : selected
    ?? comp?.periods?.find((p) => p.is_current)
    ?? comp?.periods?.[comp.periods.length - 1]
  const dayN = comp?.comparison
  const period = cur
    ? { start_date: cur.period_start, end_date: cur.period_end }
    : data.budget?.period
  const bucket = custom
    ? { total: custom.expense, segments: custom.segments }
    : (cur
    ? cats?.buckets?.find(
      (b) => b.budget_period_id === cur.budget_period_id)
    : undefined)
    ?? cats?.buckets?.find((b) => b.is_partial)
    ?? cats?.buckets?.[cats.buckets.length - 1]
  const segs = [...(bucket?.segments ?? [])]
    .filter((s) => s.amount > 0)
    .sort((a, b) => b.amount - a.amount)
  const top = segs.slice(0, 7)
  const rest = segs.slice(7).reduce((s, x) => s + x.amount, 0)
  const totalOut = bucket?.total ?? segs.reduce((s, x) => s + x.amount, 0)
  const days = (() => {
    if (!cur) return 1
    const start = new Date(`${cur.period_start}T00:00:00Z`).getTime()
    const end = new Date(`${cur.period_end}T00:00:00Z`).getTime()
    const cap = Math.min(Date.now(), end)
    return Math.max(1, Math.round((cap - start) / 86400000) + 1)
  })()
  const perDay = (amount: number) =>
    `${compactIdr(Math.round(amount / days))}/day`

  // Savings balance comes from the accounts themselves (reserved /
  // savings / deposit IDR accounts), NOT from this cycle's income:
  // early in a cycle income can still be Rp0 while savings exist.
  const savingsAccounts = (data.position?.asset_accounts ?? [])
    .filter((a) => a.active !== false && a.currency !== 'USD'
      && (a.reserved
        || ['SAVINGS', 'DEPOSIT', 'TIME_DEPOSIT', 'FIXED_DEPOSIT',
          'SAVINGS_FUND'].includes((a.subtype ?? '').toUpperCase())))
    .sort((a, b) => b.balance_as_of - a.balance_as_of)
  const savingsBalance = savingsAccounts
    .reduce((sum, a) => sum + a.balance_as_of, 0)
  const trackedAssets = data.position?.tracked_assets ?? 0
  // Rate = net / income of a cycle; fall back to the latest cycle
  // that actually has income so it never reads empty mid-cycle.
  const ratePeriod = cur && cur.income > 0 ? cur
    : [...(comp?.periods ?? [])].reverse()
        .find((x) => x.income > 0) ?? null
  const rateIsCurrent = !!ratePeriod && !!cur
    && ratePeriod.budget_period_id === cur.budget_period_id

  const tapCat = (id: number | null) => {
    if (id == null) return
    if (openCat === id) { setOpenCat(null); setCatTx(null); return }
    setOpenCat(id); setCatTx(null)
    getTransactionHistory(initData, 1, 5, { categoryId: id })
      .then(setCatTx).catch(() => setCatTx(null))
  }

  if (failed) {
    return <section className="v3-card"><p className="v3-note">
      Couldn't load Insight. Try again later.</p></section>
  }
  return (<>
    <section className="v3-card" aria-label="Money in vs out selected period">
      <b className="v3-head-ic"><Icon name="trending" size={16} />
        Cash Flow Trend</b>
      <small>{period
        ? `${custom ? 'Custom' : 'Cycle'} ${fmtDay(period.start_date)} – ${fmtDay(period.end_date)}`
        : 'This cycle'}</small>
      {!cur
        ? <p className="v3-note">Not enough data for this cycle yet.</p>
        : (<>
          <div className="qw-flow-legend">
            <span className="in">↑ {compactIdr(cur.income)}
              <small>Income</small></span>
            <span className="out">↓ {compactIdr(cur.expense)}
              <small>Expense</small></span>
            <ChartLegend items={[
              { name: 'Income', color: '#2F7D6B' },
              { name: 'Expense', color: '#D9A05B' }]} />
          </div>
          {(() => {
            const weeks = !custom && cur.is_current && flowBuckets
              ? cycleWeeks(flowBuckets, cur.period_start, cur.period_end) : []
            const periodBuckets = (comp?.periods ?? []).map((x) => ({
              label: x.short_label,
              detail: `${fmtDay(x.period_start)} – ${fmtDay(x.period_end)}`,
              income: x.income, expense: x.expense }))
            const buckets = weeks.length > 0 ? weeks
              : periodBuckets.length > 0 && !custom ? periodBuckets
              : [{ label: custom ? 'Custom' : 'This cycle',
                  detail: `${fmtDay(cur.period_start)} – ${fmtDay(cur.period_end)}`,
                  income: cur.income, expense: cur.expense }]
            return <FlowBars buckets={buckets}
              incomeLabel="Income" expenseLabel="Expense" />
          })()}
          <small>{custom
            ? `Custom range · net ${compactIdr(custom.net)}`
            : cur && !cur.is_current
            ? previous
              ? `Vs previous cycle: out ${compactIdr(cur.expense)}`
                + ` vs ${compactIdr(previous.expense)}`
              : 'Vs previous cycle: not enough data yet'
            : !dayN || dayN.previous_expense == null
              ? 'Vs last cycle: not enough data yet'
              : `Day ${dayN.day_n}: out ${compactIdr(dayN.current_expense)}`
                + ` vs ${compactIdr(dayN.previous_expense)} last cycle`
                + (dayN.delta != null
                  ? dayN.delta === 0 ? ' (same)'
                    : ` (${compactIdr(Math.abs(dayN.delta))} ${
                      dayN.delta > 0 ? 'more' : 'less'})`
                  : '')}</small>
        </>)}
    </section>
    {cur && cur.cash_outflow != null && (
    <section className="v3-card" aria-label="Cash outflow">
      <small>Cash Outflow</small>
      <div className="v3-big">{compactIdr(cur.cash_outflow)}</div>
      <small>Money that actually left your accounts this period</small>
      <Row label="Expense paid" sub="Paid from your accounts"
        right={compactIdr(cur.expense_paid ?? 0)} />
      <Row label="Debt repayment" sub="Not expense, not budget"
        right={compactIdr(cur.debt_repayment ?? 0)} />
      {(cur.repayments ?? []).map((r) => (
        <Row key={r.account_id ?? r.name} label={r.name}
          sub={`${r.sources.join(', ')} \u2192 ${r.name}${r.count > 1 ? ` \u00b7 ${r.count}\u00d7` : ''}`}
          right={compactIdr(r.amount)} />
      ))}
      <small>Repaying debt reduces what you owe, so it stays out of
        Expense and budget. Credit-card spending counts here when
        the card is repaid, not twice.</small>
    </section>)}
    <section className="v3-card" aria-label="Savings rate">
      <small>Savings Rate</small>
      <div className="v3-big">{compactIdr(savingsBalance)}</div>
      <small>in savings accounts{trackedAssets > 0
        ? ` · ${Math.round((savingsBalance / trackedAssets) * 100)}% of tracked assets`
        : ''}</small>
      {savingsAccounts.length > 0
        ? savingsAccounts.slice(0, 5).map((a) => (
          <Row key={a.account_id} label={a.name}
            sub={a.reserved ? 'Reserved' : 'Savings'}
            right={compactIdr(a.balance_as_of)} />))
        : <p className="v3-note">No savings accounts yet. Mark an account Reserved in Settings and it shows here.</p>}
      {ratePeriod
        ? (<>
          <div className="v3-big">
            {Math.round((ratePeriod.net / ratePeriod.income) * 100)}%
          </div>
          <small>{rateIsCurrent
            ? `This cycle: net ${compactIdr(ratePeriod.net)} ÷ income ${compactIdr(ratePeriod.income)}`
            : `No income recorded this cycle yet, so this uses ${ratePeriod.short_label}: net ${compactIdr(ratePeriod.net)} ÷ income ${compactIdr(ratePeriod.income)}`}</small>
          {(comp?.periods ?? []).some((x) => x.income > 0)
            ? <RateBars buckets={(comp?.periods ?? [])
                .filter((x) => x.income > 0).map((x) => ({
                  label: x.short_label,
                  detail: `${fmtDay(x.period_start)} – ${fmtDay(x.period_end)}`,
                  rate: (x.net / x.income) * 100,
                  net: x.net, income: x.income }))} />
            : null}
        </>)
        : <small>Rate = net ÷ income per cycle. It appears once income is recorded; the balance above is what you already have saved.</small>}
    </section>
    <section className="v3-card" aria-label="Expense breakdown">
      <small>Expense Breakdown</small>
      {top.length === 0 || totalOut <= 0
        ? <p className="v3-note">Not enough data yet.</p>
        : (
          <div className="qw-donut-wrap">
            <svg className="qw-donut" viewBox="0 0 42 42" role="img"
              aria-label={`Expense breakdown, total ${compactIdr(totalOut)}`}>
              <circle cx="21" cy="21" r="15.9" fill="none"
                stroke="var(--v3-track)" strokeWidth="6" />
              <text x="21" y="20" textAnchor="middle"
                fontSize="5.2" fontWeight="800" fill="var(--v3-text)">
                {compactIdr(totalOut)}</text>
              <text x="21" y="25.5" textAnchor="middle"
                fontSize="3.4" fill="var(--v3-muted)">spent</text>
              {(() => { let off = 25; return top.map((x, i) => {
                const frac = x.amount / totalOut
                const el = (<circle key={x.category_id ?? x.name}
                  cx="21" cy="21" r="15.9" fill="none"
                  stroke={categoryVisual(x.name).bar === '#183B32' && i > 0 ? DONUT_COLORS[i % DONUT_COLORS.length] : categoryVisual(x.name).bar}
                  strokeWidth="6"
                  strokeDasharray={`${frac * 100} ${100 - frac * 100}`}
                  strokeDashoffset={off} />)
                off -= frac * 100; return el }) })()}
            </svg>
            <ul className="qw-legend">
              {top.slice(0, 5).map((x, i) => (
                <li key={x.category_id ?? x.name}>
                  <span className="qw-swatch" aria-hidden="true"
                    style={{ background: categoryVisual(x.name).bar === '#183B32' && i > 0 ? DONUT_COLORS[i % DONUT_COLORS.length] : categoryVisual(x.name).bar }} />
                  <span>{x.name}</span>
                  <b>{Math.round((x.amount / totalOut) * 100)}%</b>
                </li>))}
            </ul>
          </div>)}
    </section>
    <section className="v3-card" aria-label="Where the money went">
      <small>Where the money went</small>
      {top.length === 0
        ? <p className="v3-note">No spending this cycle yet.</p>
        : top.map((s) => (
          <div key={s.category_id ?? s.name} className="qw-cat-block">
            <button type="button" className="v3-row v3-row-btn"
              aria-expanded={s.category_id != null
                && openCat === s.category_id}
              onClick={() => tapCat(s.category_id)}>
              <CategoryChip name={s.name} size={38} />
              <span className="v3-row-main"><span>{s.name}</span>
                <small>{perDay(s.amount)}</small></span>
              <b>{compactIdr(s.amount)}
                {totalOut > 0
                  ? ` · ${Math.round((s.amount / totalOut) * 100)}%` : ''}
              </b>
            </button>
            <Bar value={s.amount} max={top[0].amount} tone="a"
              color={categoryVisual(s.name).bar} />
            {s.category_id != null && openCat === s.category_id && (
              <div className="v3-cat-tx">
                {!catTx
                  ? <small>Loading transactions…</small>
                  : catTx.items.length === 0
                    ? <small>No transactions in this category yet.</small>
                    : catTx.items.map((t) => (
                      <Row key={t.id}
                        label={t.description || t.tx_type}
                        sub={fmtDay(t.tx_date)}
                        right={compactIdr(Math.abs(
                          t.movements.reduce(
                            (a, m) => a + Math.min(0, m.balance_delta), 0)
                          || t.movements[0]?.balance_delta || 0))} />
                    ))}
              </div>
            )}
          </div>
        ))}
      {rest > 0 && <Row label="Other" right={compactIdr(rest)} />}
    </section>
    <section className="v3-card" aria-label="Spending by account">
      <small>Spending by account · burn rate {perDay(totalOut)}</small>
      {(() => {
        const items = custom ? custom.accounts : breakdown?.items
        return !items || items.length === 0
          ? <p className="v3-note">No account spending in this period.</p>
          : items.map((a) => (
            <div key={a.account_id}>
              <Row label={a.name} chip
                right={`${compactIdr(a.amount)} · ${perDay(a.amount)}`} />
              <Bar value={a.amount} max={items[0].amount} tone="a"
                color={categoryVisual(a.name).bar} />
            </div>))
      })()}
    </section>
  </>)
}

/* ---------- Budget ---------- */

export function splitBudget(data: MiniAppSummary) {
  const parents = (data.budget?.parents ?? []).filter(
    (p) => p.tx_type !== 'ALLOCATION' && p.tx_type !== 'INCOME')
  const ber = parents.filter((p) => p.ceiling > 0)
  const belum = parents.filter((p) => !(p.ceiling > 0) && p.actual > 0)
  return {
    ber, belum,
    berActual: ber.reduce((s, p) => s + p.actual, 0),
    berCeiling: ber.reduce((s, p) => s + p.ceiling, 0),
    belumActual: belum.reduce((s, p) => s + p.actual, 0),
  }
}

function Budget({ data, onAtur, categories, selected, custom,
  onSeeDetails }: {
  data: MiniAppSummary; onAtur: () => void
  categories?: ExpenseByCategory | null; selected?: Period | null
  custom?: CustomRange | null; onSeeDetails?: () => void
}) {
  const current = splitBudget(data)
  const bucket = custom
    ? { segments: custom.segments }
    : selected && !selected.is_current
    ? categories?.buckets?.find(
      (b) => b.budget_period_id === selected.budget_period_id)
    : undefined
  const ceilings = new Map((data.budget?.parents ?? [])
    .map((x) => [x.id, x.ceiling]))
  const hist = bucket ? {
    ber: bucket.segments.filter((x) => x.category_id != null
      && (ceilings.get(x.category_id) ?? 0) > 0).map((x) => ({
      id: x.category_id as number, name: x.name, actual: x.amount,
      ceiling: ceilings.get(x.category_id as number) as number })),
    belum: bucket.segments.filter((x) => !(x.category_id != null
      && (ceilings.get(x.category_id) ?? 0) > 0)).map((x, i) => ({
      id: x.category_id ?? -i - 1, name: x.name, actual: x.amount,
      ceiling: 0 })),
  } : null
  const ber = hist?.ber ?? current.ber
  const belum = hist?.belum ?? current.belum
  const berActual = hist
    ? ber.reduce((sum, x) => sum + x.actual, 0) : current.berActual
  const berCeiling = hist
    ? ber.reduce((sum, x) => sum + x.ceiling, 0) : current.berCeiling
  const belumActual = hist
    ? belum.reduce((sum, x) => sum + x.actual, 0) : current.belumActual
  const usedPct = berCeiling > 0
    ? Math.round((berActual / berCeiling) * 100) : null
  const pace = (() => {
    const per = custom
      ? { start: custom.start, end: custom.end }
      : selected
        ? { start: selected.period_start, end: selected.period_end }
        : data.budget?.period
          ? { start: data.budget.period.start_date,
              end: data.budget.period.end_date } : null
    if (!per || usedPct === null) return null
    const start = new Date(`${per.start}T00:00:00Z`).getTime()
    const end = new Date(`${per.end}T00:00:00Z`).getTime()
    if (!(end > start)) return null
    const elapsed = Math.min(100, Math.max(0,
      ((Math.min(Date.now(), end) - start) / (end - start)) * 100))
    return { elapsed: Math.round(elapsed), ahead: usedPct > elapsed + 10 }
  })()
  return (<>
    <section className="v3-card v3-hero qw-budget-hero"
      aria-label="Categories with a budget">
      <small>Current cycle · categories with a budget{hist ? ' · vs current ceilings' : ''}</small>
      <div className="qw-ring-row">
        {berCeiling > 0 && (
          <Ring value={berActual} max={berCeiling} label="used" />)}
        <div>
          <small>Spent so far</small>
          <div className="v3-big">{idr(berActual)}</div>
          <small>{berCeiling > 0
            ? `Budgeted ${idr(berCeiling)} (${usedPct}%)`
            : 'No categories have a budget yet'}</small>
          {berCeiling > 0 && (
            <div className="qw-remaining">
              <small>{berCeiling - berActual >= 0
                ? 'Remaining' : 'Over budget'}</small>
              <b>{idr(Math.abs(berCeiling - berActual))}</b>
            </div>)}
        </div>
      </div>
      {berCeiling > 0 && (
        <Bar value={berActual} max={berCeiling}
          tone={berActual > berCeiling ? 'n' : 'g'} />)}
    </section>
    {pace && (
      <section className="qw-alert" aria-label="Budget pace">
        <Icon name="alert" size={20} />
        <span>
          <b>{pace.ahead ? 'Spending is ahead of pace' : 'Spending pace'}</b>
          <br />{usedPct}% of budget used with {pace.elapsed}% of the
          cycle elapsed.
          {onSeeDetails && (<>{' '}
            <button type="button" className="qw-see"
              onClick={onSeeDetails}>See details</button></>)}
        </span>
      </section>)}
    <section className="v3-card" aria-label="Budget by category">
      <small>Budget by Category</small>
      {ber.length === 0
        ? <p className="v3-note">No budget yet. Tap Set up to start.</p>
        : ber.map((p) => {
          const over = p.actual > p.ceiling
          const pc = Math.round((p.actual / p.ceiling) * 100)
          return (
            <div key={p.id} className="qw-cat-block">
              <Row label={p.name} chip
                sub={`${compactIdr(p.actual)} / ${compactIdr(p.ceiling)}${over ? '' : ` · ${compactIdr(p.ceiling - p.actual)} left`}`}
                tone={over ? 'v3-neg' : undefined}
                right={over
                  ? `${pc}% · ${compactIdr(p.actual - p.ceiling)} over`
                  : `${pc}%`} />
              <Bar value={p.actual} max={p.ceiling}
                tone={over ? 'n' : 'a'}
                color={over ? undefined : categoryVisual(p.name).bar} />
            </div>
          )
        })}
      <button type="button" className="v3-row v3-row-btn" onClick={onAtur}>
        <span className="v3-row-main"><span>Set up budget</span></span>
        <b aria-hidden="true">›</b>
      </button>
    </section>
    <section className="v3-card" aria-label="No budget yet">
      <small>No budget yet · {idr(belumActual)}</small>
      {belum.length === 0
        ? <p className="v3-note">All spending is covered by a budget.</p>
        : [...belum].sort((a, b) => b.actual - a.actual)
          .slice(0, 5).map((p) => (
            <Row key={p.id} label={p.name} chip right={idr(p.actual)} />
          ))}
      {belum.length > 5 && <small>+ {belum.length - 5} more categor{belum.length - 5 === 1 ? 'y' : 'ies'}</small>}
    </section>
  </>)
}

/* ---------- Utang & target ---------- */

function Utang({ data, trend, selected, custom }: {
  data: MiniAppSummary; trend?: AccountTrend | null
  selected?: Period | null; custom?: CustomRange | null
}) {
  const pos = data.position
  const dh = data.debt_health
  const items = (dh?.debt_items ?? []).filter((d) => d.owed > 0)
  const alloc = (data.budget?.parents ?? []).filter(
    (p) => p.tx_type === 'ALLOCATION')
  const allocActual = alloc.reduce(
    (s, p) => s + (p.allocation_actual ?? p.actual), 0)
  const allocCeiling = alloc.reduce((s, p) => s + p.ceiling, 0)
  const goals = data.goals ?? []
  const snap = custom
    ? { total_assets: custom.total_assets, debt: custom.debt }
    : selected && !selected.is_current
    ? trend?.buckets?.find(
      (b) => b.budget_period_id === selected.budget_period_id)
    : undefined
  return (<>
    <section className="v3-card v3-hero" aria-label="Net worth">
      <small>Net worth{snap ? (custom ? ' at range end' : ' at period end') : ''}</small>
      <div className="v3-big">{compactIdr(snap
        ? snap.total_assets - snap.debt : pos.tracked_net_worth)}</div>
      <small>Assets {compactIdr(snap?.total_assets
        ?? pos.tracked_assets)} minus debt{' '}
        {compactIdr(snap?.debt ?? pos.tracked_liabilities)}</small>
      {snap && <small>Payoff, limits and goals below are current.</small>}
      <HeroLeaf />
    </section>
    <section className="v3-card" aria-label="Payoff and limit progress">
      {items.length === 0
        ? <p className="v3-note">No debt recorded. Nice.</p>
        : items.map((d) => {
          const inst = d.installment
          const paidPct = inst?.paid_count != null && inst.total_count
            ? (inst.paid_count / inst.total_count) * 100
            : d.remaining_pct != null ? 100 - d.remaining_pct : null
          return (
            <div key={d.account_id ?? d.name}>
              <Row label={d.name} chip
                sub={inst?.paid_count != null && inst.total_count
                  ? `${inst.paid_count} of ${inst.total_count} instalments`
                    + (inst.next_due
                      ? ` · next ${fmtDay(inst.next_due)}` : '')
                  : undefined}
                right={paidPct != null
                  ? `${Math.round(paidPct)}% paid off` : idr(d.owed)} />
              {paidPct != null && (
                <Bar value={paidPct} max={100} tone="g" />)}
              {d.credit_limit != null && d.utilization_pct != null && (
                <>
                  <Row label="Limit used"
                    right={`${Math.round(d.utilization_pct)}%`} />
                  <Bar value={d.owed} max={d.credit_limit} tone="w" />
                </>
              )}
              <small>Remaining {idr(d.owed)}</small>
            </div>
          )
        })}
      {dh?.debt_service_ratio_pct != null && (
        <Row label="Debt payments as share of income"
          right={`${Math.round(dh.debt_service_ratio_pct)}%`} />)}
    </section>
    <section className="v3-card" aria-label="Goals and allocation">
      {allocCeiling > 0 && (
        <div>
          <Row label="Allocation this cycle"
            sub={`${compactIdr(allocActual)} / ${compactIdr(allocCeiling)}`}
            right={`${Math.round((allocActual / allocCeiling) * 100)}%`} />
          <Bar value={allocActual} max={allocCeiling} tone="a" />
        </div>
      )}
      {goals.length === 0 && allocCeiling === 0
        ? <p className="v3-note">No savings goals yet.</p>
        : goals.map((g) => {
          const saved = g.current_saved ?? g.current_amount ?? 0
          const target = g.target_amount ?? 0
          const pc = target > 0 ? (saved / target) * 100 : null
          return (
            <div key={g.id}>
              <Row label={g.name} chip
                sub={target > 0
                  ? `${compactIdr(saved)} / ${compactIdr(target)}`
                  : 'No target set'}
                right={pc != null
                  ? `${pc < 1 ? pc.toFixed(1)
                    : Math.round(pc)}%`
                  : compactIdr(saved)} />
              {pc != null && <Bar value={saved} max={target} tone="a"
                color={categoryVisual(g.name).bar} />}
            </div>
          )
        })}
    </section>
  </>)
}

export default function InsightV3({ data, initData, comparison,
  categories, onAturBudget, mode = 'budget', onBack, onSeeDetails }: {
  data: MiniAppSummary
  initData: string
  comparison?: PeriodComparison | null
  categories?: ExpenseByCategory | null
  onAturBudget: () => void
  mode?: 'budget' | 'analytics'
  onBack?: () => void
  onSeeDetails?: () => void
}) {
  const [seg, setSeg] = useState<Seg>('budget')
  const [comp, setComp] = useState(comparison ?? null)
  const [cats, setCats] = useState(categories ?? null)
  const [trend, setTrend] = useState<AccountTrend | null>(null)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const today = new Date().toISOString().slice(0, 10)
  const monthAgo = new Date(Date.now() - 29 * 86400000)
    .toISOString().slice(0, 10)
  const [customOpen, setCustomOpen] = useState(false)
  const [customStart, setCustomStart] = useState(monthAgo)
  const [customEnd, setCustomEnd] = useState(today)
  const [custom, setCustom] = useState<CustomRange | null>(null)
  const [customError, setCustomError] = useState('')
  const applyCustom = () => {
    if (!customStart || !customEnd || customEnd < customStart) {
      setCustomError('Pick a valid date range.'); return
    }
    setCustomError('')
    getCustomRange(initData, customStart, customEnd)
      .then(setCustom)
      .catch(() => setCustomError('Custom range failed to load.'))
  }
  useEffect(() => {
    let live = true
    if (comparison === undefined) {
      getPeriodComparison(initData)
        .then((v) => { if (live) setComp(v) }).catch(() => {})
    }
    if (categories === undefined) {
      getExpenseByCategory(initData, 'cycle')
        .then((v) => { if (live) setCats(v) }).catch(() => {})
    }
    getAccountTrend(initData, 'cycles')
      .then((v) => { if (live) setTrend(v) }).catch(() => {})
    return () => { live = false }
  }, [initData, comparison, categories])
  const periods = comp?.periods ?? []
  const selected = periods.find((x) => x.budget_period_id === selectedId)
    ?? periods.find((x) => x.is_current)
    ?? periods[periods.length - 1] ?? null
  const idx = selected ? periods.indexOf(selected) : -1
  const previous = idx > 0 ? periods[idx - 1] : null
  return (
    <div className="v3-insight">
      {mode === 'analytics' && onBack && (
        <button type="button" className="v3-row v3-row-btn"
          onClick={onBack}>
          <span className="v3-row-main"><span>‹ Back</span></span>
        </button>)}
      <h1 className="v3-halo">{mode === 'analytics' ? 'Analytics' : 'Budget'}</h1>
      {periods.length > 0 && (
        <div className="v3-period-row" role="group"
          aria-label="Filter by period">
          {[...periods].reverse().map((x) => (
            <button key={x.budget_period_id} type="button"
              className={`v3-chip${!custom && selected?.budget_period_id
                === x.budget_period_id ? ' on' : ''}`}
              aria-pressed={!custom && selected?.budget_period_id
                === x.budget_period_id}
              onClick={() => { setCustom(null); setCustomOpen(false); setSelectedId(x.budget_period_id) }}>
              {x.is_current ? 'Current cycle' : x.short_label}
            </button>
          ))}
          <button type="button"
            className={`v3-chip${custom ? ' on' : ''}`}
            aria-pressed={!!custom} aria-expanded={customOpen}
            onClick={() => setCustomOpen((v) => !v)}>Custom</button>
        </div>
      )}
      {(customOpen || custom) && (
        <div className="v3-custom-range">
          <label>From<input type="date" value={customStart}
            max={customEnd || today} aria-label="Custom range start"
            onChange={(e) => setCustomStart(e.target.value)} /></label>
          <label>To<input type="date" value={customEnd}
            min={customStart} max={today} aria-label="Custom range end"
            onChange={(e) => setCustomEnd(e.target.value)} /></label>
          <button type="button" className="v3-chip on"
            onClick={applyCustom}>Apply</button>
          {customError && <small role="alert">{customError}</small>}
        </div>
      )}
      {(custom || selected) && (
        <small className="v3-period-range">
          {custom
            ? `${fmtDay(custom.start)} – ${fmtDay(custom.end)}`
            : selected
              ? `${fmtDay(selected.period_start)} – ${fmtDay(selected.period_end)}`
              : ''}
        </small>
      )}
      {mode === 'budget' && (
        <div className="v3-seg" role="tablist" aria-label="Budget sections">
          {SEGS.map((s) => (
            <button key={s.id} type="button" role="tab"
              aria-selected={seg === s.id}
              className={seg === s.id ? 'on' : ''}
              onClick={() => setSeg(s.id)}><Icon name={s.icon} size={16} /> {s.label}</button>
          ))}
        </div>)}
      {mode === 'analytics' && (
        <Arus initData={initData} data={data} comparison={comp}
          categories={cats} selected={selected} previous={previous}
          custom={custom} />)}
      {mode === 'budget' && seg === 'budget' && (
        <Budget data={data} onAtur={onAturBudget} categories={cats}
          selected={selected} custom={custom}
          onSeeDetails={onSeeDetails} />)}
      {mode === 'budget' && seg === 'utang' && (
        <Utang data={data} trend={trend} selected={selected}
          custom={custom} />)}
    </div>
  )
}
