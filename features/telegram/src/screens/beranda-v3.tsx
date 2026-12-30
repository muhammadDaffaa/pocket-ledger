// Beranda v3 (Fase 2, 30 Dec 2026): mockup v3 = spec.
// Hero saldo tersedia + tren 30 hari + aman per hari; "Perlu
// perhatian" maks 3 (hilang kalau kosong); satu kartu tagihan
// jatuh tempo + transaksi terakhir (tanpa BALANCE_CORRECTION).
// Tidak ada kartu lain. Satu basis waktu: siklus gajian (anchor
// dari budget_config, default 25). Angka dari API summary +
// account-trend read-only; tidak ada angka mockup di sini.
import { useEffect, useRef, useState } from 'react'
import {
  getAccountTrend, getCashflow, getPeriodComparison,
  type AccountTrend, type CalendarTx, type CashflowBucket,
  type MiniAppSummary, type PeriodComparison,
  type RecurringOccurrence,
} from '../api'
import {
  CategoryChip, FlowBars, HeroLeaf, categoryVisual,
} from '../category-visual'
import { idr, isMasked, money } from '../privacy'
import { Icon } from '../components/icons'
import './beranda-v3.css'

const DAY = 86_400_000
const parse = (iso: string) => Date.parse(`${iso}T00:00:00Z`)
const isoOf = (t: number) => new Date(t).toISOString().slice(0, 10)

export type Cycle = { start: string; end: string; payday: string; sisaHari: number }

/** Siklus gajian: mulai tgl anchor, berakhir sehari sebelum
 *  anchor bulan berikutnya. sisaHari = hari ke akhir siklus
 *  (mockup: 30 Des, siklus s.d. 24 Jan = 25 hari), min 1. */
export function cycleWindow(today: string, anchor = 25): Cycle {
  const d = new Date(`${today}T00:00:00Z`)
  const y = d.getUTCFullYear(); const m = d.getUTCMonth()
  const start = d.getUTCDate() >= anchor
    ? Date.UTC(y, m, anchor) : Date.UTC(y, m - 1, anchor)
  const payday = start === Date.UTC(y, m, anchor)
    ? Date.UTC(y, m + 1, anchor) : Date.UTC(y, m, anchor)
  const end = payday - DAY
  return {
    start: isoOf(start), end: isoOf(end), payday: isoOf(payday),
    sisaHari: Math.max(1, Math.round((end - parse(today)) / DAY)),
  }
}

/** Aman per hari = (saldo tersedia − tagihan jatuh tempo
 *  sebelum gajian) ÷ sisa hari. Negatif tetap ditampilkan. */
export function amanPerHari(available: number, billsBeforePayday: number,
  sisaHari: number): number {
  return Math.floor((available - billsBeforePayday) / Math.max(1, sisaHari))
}

/** Tagihan belum lunas (overdue + berikutnya), dedupe, urut tanggal. */
export function collectDues(data: MiniAppSummary): RecurringOccurrence[] {
  const r = data.recurring
  if (!r) return []
  return [
    ...(r.overdue ?? []),
    ...(r.global_next_due && !r.global_next_due.overdue
      ? [r.global_next_due] : []),
    ...(r.remaining_items ?? []).flatMap((i) => i.occurrences),
  ].filter((o) => o.remaining_amount > 0 && o.payment_status !== 'paid')
    .filter((o, i, arr) => arr.findIndex(
      (x) => x.obligation_id === o.obligation_id && x.date === o.date) === i)
    .sort((a, b) => a.date.localeCompare(b.date))
}

export const EARLY_PAY_WINDOW_DAYS = 7

/** One display row per bill: overdue/unpaid first, else the
 *  paid-early occurrence (grey) with its next due. Falls back to
 *  deriving from occurrences when an older payload has no
 *  bill_statuses. */
export function collectBillStatuses(data: MiniAppSummary):
  RecurringOccurrence[] {
  const r = data.recurring
  if (!r) return []
  if (r.bill_statuses?.length) {
    return [...r.bill_statuses].sort((a, b) => {
      const rank = (o: RecurringOccurrence) =>
        o.overdue ? 0 : o.payment_status === 'paid' ? 2 : 1
      return rank(a) - rank(b) || a.date.localeCompare(b.date)
    })
  }
  return collectDues(data)
}

export function billStatusLine(o: RecurringOccurrence,
  today: string): { text: string; early?: boolean } {
  const due = fmtDay(o.date)
  if (o.payment_status === 'paid') {
    const paidDay = o.paid_date ? fmtDay(o.paid_date) : null
    const early = (o.paid_early_days ?? 0) > 0
    const saved = (o.savings_amount ?? 0) > 0
      ? ` · saved ${idr(o.savings_amount!)} vs ${idr(o.amount)}` : ''
    const next = o.next_due_date
      ? ` · next due ${fmtDay(o.next_due_date)}` : ''
    return { text: `${early ? 'Paid early' : 'Paid'}${
      paidDay ? ` ${paidDay}` : ''}${saved}${next}` }
  }
  if (o.overdue) {
    return { text: `${o.days_late} day${o.days_late === 1 ? '' : 's'}`
      + ` overdue · due ${due}` }
  }
  const days = Math.round((parse(o.date) - parse(today)) / DAY)
  const when = days === 0 ? `Due today · ${due}`
    : days === 1 ? `Due tomorrow · ${due}`
    : `Due in ${days} days · ${due}`
  const partial = o.payment_status === 'partial'
    ? ` · partly paid ${idr(o.paid_amount)} of ${idr(o.amount)}` : ''
  if (days <= EARLY_PAY_WINDOW_DAYS) {
    return { early: true, text: `${when}${partial} · early-pay`
      + ' window open — pay the actual amount if cheaper' }
  }
  const opens = isoOf(parse(o.date) - EARLY_PAY_WINDOW_DAYS * DAY)
  return { text: `${when}${partial} · early-pay window opens`
    + ` ${fmtDay(opens)}` }
}

export function compactIdr(n: number): string {
  if (isMasked()) return idr(n)
  const abs = Math.abs(n); const sign = n < 0 ? '−' : ''
  if (abs >= 1_000_000) {
    return `${sign}Rp${(abs / 1_000_000).toLocaleString('en-GB',
      { maximumFractionDigits: 1 })}M`
  }
  if (abs >= 1_000) return `${sign}Rp${Math.round(abs / 1_000)}k`
  return idr(n)
}

/** Weekly in/out bars for the current cycle from real daily
 *  cashflow buckets (30d endpoint): W1 = cycle days 1-7, etc.
 *  Buckets before the cycle start are excluded; empty result
 *  means caller falls back to the aggregate in/out pair. */
export function cycleWeeks(buckets: CashflowBucket[],
  cycleStart: string, cycleEnd?: string): { label: string;
  income: number; expense: number }[] {
  const start = parse(cycleStart)
  const weeks = new Map<number, { income: number; expense: number }>()
  for (const b of buckets) {
    if (!b.period_start) continue
    const day = Math.floor((parse(b.period_start) - start) / DAY)
    if (day < 0 || day > 41) continue
    const w = Math.floor(day / 7)
    const cur = weeks.get(w) ?? { income: 0, expense: 0 }
    cur.income += b.income; cur.expense += b.expense
    weeks.set(w, cur)
  }
  if (weeks.size === 0) return []
  // Pad to the full cycle (W1..W5): future weeks are empty
  // ghost bars, not invented amounts.
  const cycleWeeksTotal = cycleEnd
    ? Math.min(5, Math.ceil(
        ((parse(cycleEnd) - start) / DAY + 1) / 7)) : 0
  const maxW = Math.max(...weeks.keys(), cycleWeeksTotal - 1)
  return Array.from({ length: maxW + 1 }, (_, w) => ({
    label: `W${w + 1}`,
    income: weeks.get(w)?.income ?? 0,
    expense: weeks.get(w)?.expense ?? 0,
  }))
}

/** Daily in/out buckets inside the cycle (reference: many thin
 *  daily bars, not chunky W1-W5). Real buckets only; missing
 *  days stay absent, never invented. */
export function cycleDays(buckets: CashflowBucket[],
  cycleStart: string, cycleEnd: string): { label: string;
  income: number; expense: number }[] {
  const byDay = new Map(buckets
    .filter((b) => b.period_start
      && b.period_start >= cycleStart && b.period_start <= cycleEnd)
    .map((b) => [b.period_start!, b]))
  const total = Math.min(31, Math.round(
    (parse(cycleEnd) - parse(cycleStart)) / DAY) + 1)
  // Pad the full cycle: future days are empty ghost bars (same
  // precedent as cycleWeeks), so bars stay thin like reference.
  return Array.from({ length: total }, (_, i) => {
    const iso = isoOf(parse(cycleStart) + i * DAY)
    const b = byDay.get(iso)
    return {
      label: i % 7 === 0 ? iso.slice(8) : '',
      income: b?.income ?? 0, expense: b?.expense ?? 0,
    }
  })
}

const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB',
      { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC' })
}

function useCountUp(target: number): number {
  const [value, setValue] = useState(target)
  const ran = useRef(false)
  useEffect(() => {
    if (ran.current) return
    ran.current = true
    const reduce = window.matchMedia?.(
      '(prefers-reduced-motion: reduce)').matches
    if (reduce || isMasked() || target === 0) { setValue(target); return }
    const t0 = performance.now()
    let raf = 0
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / 600)
      setValue(Math.round(target * p))
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [target])
  return value
}

function Trend({ initData, trend: injected }: {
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
  // Hanya periode yang ada datanya; <2 titik = belum cukup data,
  // bukan garis nol.
  const pts = (trend?.buckets ?? []).map((b) => b.available)
  if (failed || pts.length < 2) {
    return <p className="v3-note">
      {failed ? "Couldn't load trend" : 'Trend: not enough data yet'}</p>
  }
  const min = Math.min(...pts); const max = Math.max(...pts)
  const span = max - min || 1
  const W = 320; const H = 60
  const d = pts.map((v, i) =>
    `${i === 0 ? 'M' : 'L'}${((i / (pts.length - 1)) * W).toFixed(1)},${
      (H - 4 - ((v - min) / span) * (H - 8)).toFixed(1)}`).join(' ')
  const delta = pts[pts.length - 1] - pts[0]
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="v3-trend" role="img"
      preserveAspectRatio="none"
      aria-label={`Available balance trend, last 30 days, ${
        delta >= 0 ? 'up' : 'down'} ${idr(Math.abs(delta))}`}>
      <path d={d} fill="none" strokeWidth="3" strokeLinejoin="round"
        strokeLinecap="round" />
    </svg>
  )
}

type Attention = {
  key: string; title: string; sub?: string; right: string
  tone: 'warn' | 'neg' | ''; onTap?: () => void; tapLabel?: string
}

export default function BerandaV3({ data, initData, trend,
  comparison, cashflow, onPayObligation, onOpenBudget, onOpenReimburse,
  onEditTransaction, onOpenAnalytics, onOpenAccounts }: {
  data: MiniAppSummary
  initData: string
  trend?: AccountTrend | null
  comparison?: PeriodComparison | null
  cashflow?: CashflowBucket[] | null
  onPayObligation: (occ: RecurringOccurrence) => void
  onOpenBudget: () => void
  onOpenReimburse: () => void
  onEditTransaction: (tx: CalendarTx, date: string) => void
  onOpenAnalytics?: () => void
  onOpenAccounts?: () => void
}) {
  const [comp, setComp] = useState(comparison ?? null)
  useEffect(() => {
    if (comparison !== undefined) return
    let live = true
    getPeriodComparison(initData)
      .then((v) => { if (live) setComp(v) }).catch(() => {})
    return () => { live = false }
  }, [initData, comparison])
  const [flowBuckets, setFlowBuckets] =
    useState<CashflowBucket[] | null>(cashflow ?? null)
  useEffect(() => {
    if (cashflow !== undefined) return
    let live = true
    getCashflow(initData, '30d')
      .then((b) => { if (live) setFlowBuckets(b) })
      .catch(() => { /* aggregate pair bars remain */ })
    return () => { live = false }
  }, [initData, cashflow])
  const [infoOpen, setInfoOpen] = useState(false)
  const pos = data.position
  const today = data.recurring?.today
    ?? new Date().toISOString().slice(0, 10)
  const anchor = data.budget_config?.payday_anchor ?? 25
  const cycle = cycleWindow(today, anchor)
  const dues = collectDues(data)
  const billsBeforePayday = dues
    .filter((o) => o.date < cycle.payday)
    .reduce((s, o) => s + o.remaining_amount, 0)
  const aman = amanPerHari(pos.available_balance, billsBeforePayday,
    cycle.sisaHari)
  const heroValue = useCountUp(pos.available_balance)

  const ccOwed = data.debt_health?.cc_owed
    ?? pos.liability_accounts
      .filter((l) => l.subtype === 'CREDIT_CARD' && l.active !== false)
      .reduce((s, l) => s + Math.max(0, l.balance_as_of), 0)
  const overdue = dues.filter((o) => o.overdue)
  const expenseParents = (data.budget?.parents ?? []).filter(
    (b) => b.tx_type !== 'ALLOCATION' && b.tx_type !== 'INCOME')
  const noBudget = expenseParents.filter((b) => !(b.ceiling > 0)).length
  const reimburse = data.reimbursement?.amount ?? 0

  const attention: Attention[] = []
  if (overdue.length > 0) {
    attention.push({
      key: 'overdue', tone: 'neg',
      title: `${overdue.length} overdue bill${overdue.length === 1 ? '' : 's'}`,
      sub: `${overdue[0].name} · ${fmtDay(overdue[0].date)}`,
      right: idr(overdue.reduce((s, o) => s + o.remaining_amount, 0)),
    })
  }
  if (ccOwed > pos.available_balance && ccOwed > 0) {
    attention.push({
      key: 'cc', tone: 'warn',
      title: 'Card bill is higher than cash',
      sub: `Card ${idr(ccOwed)} · cash ${idr(pos.available_balance)}`,
      right: idr(ccOwed - pos.available_balance),
    })
  }
  if (reimburse > 0) {
    attention.push({
      key: 'reimburse', tone: 'warn',
      title: "Wife's claim not paid yet",
      sub: `${data.reimbursement?.claim_count ?? 0} claim${(data.reimbursement?.claim_count ?? 0) === 1 ? '' : 's'} · tap to pay`,
      right: idr(reimburse),
      onTap: onOpenReimburse, tapLabel: "Open wife's claims",
    })
  }
  if (aman < 0) {
    attention.push({
      key: 'aman', tone: 'neg',
      title: 'Bills before payday exceed cash',
      sub: `Bills ${idr(billsBeforePayday)} before ${fmtDay(cycle.payday)}`,
      right: compactIdr(aman),
    })
  }
  if (noBudget > 0 && expenseParents.length > 0) {
    attention.push({
      key: 'budget', tone: '',
      title: `${noBudget} of ${expenseParents.length} categories have no budget`,
      right: 'Set up ›', onTap: onOpenBudget,
      tapLabel: 'Set up category budgets',
    })
  }
  const shownAttention = attention.slice(0, 3)

  const recent = data.recent
    .filter((tx) => tx.tx_type.toUpperCase() !== 'BALANCE_CORRECTION')
    .slice(0, 5)
  const shownDues = collectBillStatuses(data).slice(0, 5)
  const flow = comp?.periods?.find((x) => x.is_current)
    ?? comp?.periods?.[comp.periods.length - 1] ?? null
  const budgeted = expenseParents.filter((b) => b.ceiling > 0)
  const budgetActual = budgeted.reduce((sum, b) => sum + b.actual, 0)
  const budgetCeiling = budgeted.reduce((sum, b) => sum + b.ceiling, 0)
  const budgetPct = budgetCeiling > 0
    ? Math.round((budgetActual / budgetCeiling) * 100) : null
  const accounts = pos.asset_accounts.filter((a) => a.active !== false)

  return (<>
      <h1 className="v3-halo"><span className="qw-greet"><span>Hello,</span><span>{data.user.first_name}</span></span></h1>
      <span className="qw-cycle-chip">
        <Icon name="calendar" size={14} />
        Cycle {fmtDay(cycle.start)} – {fmtDay(cycle.end)}
      </span>

      <section className="v3-card v3-hero" aria-label="Available Balance">
        <div className="v3-hero-head">
          <small className="v3-head-ic qw-eyebrow"><Icon name="wallet" size={16} /> Available Balance</small>
          <button type="button" className="v3-info-btn"
            aria-expanded={infoOpen}
            aria-label="How safe per day is calculated"
            onClick={() => setInfoOpen((v) => !v)}>
            <Icon name="info" size={18} />
          </button>
        </div>
        <div className="v3-big">{idr(heroValue)}</div>
        {flow && (
          <span className={`qw-delta${flow.net < 0 ? ' neg' : ''}`}>
            <Icon name={flow.net < 0 ? 'down' : 'up'} size={13} />
            Net {compactIdr(flow.net)} this cycle
          </span>)}
        <Trend initData={initData} trend={trend} />
        <HeroLeaf />
        {infoOpen && (
          <p className="v3-note">
            Cycle {fmtDay(cycle.start)} – {fmtDay(cycle.end)}. Safe per
            day = (available money − bills due before{' '}
            {fmtDay(cycle.payday)} of {idr(billsBeforePayday)}) ÷{' '}
            {cycle.sisaHari} days. Trend: available money over the
            last 30 days.
          </p>
        )}
      </section>

      <section className="qw-safe" aria-label="Safe to spend today">
        <Icon name="shield" size={22} />
        <span className="qw-safe-main">
          <b className={aman < 0 ? 'v3-neg' : undefined}>
            Safe to spend today ±{compactIdr(aman)}</b>
          <small>{cycle.sisaHari} day{cycle.sisaHari === 1 ? '' : 's'} to
            payday{billsBeforePayday > 0 ? ' (after bills)' : ''}</small>
        </span>
        <Icon name="chevronRight" size={18} />
      </section>

      <section className="v3-card" aria-label="Cash flow this cycle">
        <div className="qw-head">
          <b className="v3-head-ic"><Icon name="flow" size={16} />
            Cash Flow This Cycle</b>
          {onOpenAnalytics && (
            <button type="button" className="qw-see"
              onClick={onOpenAnalytics}>
              See details <Icon name="chevronRight" size={16} />
            </button>)}
        </div>
        {!flow
          ? <p className="v3-note">Not enough data yet.</p>
          : (<>
            <div className="qw-flow-legend">
              <span className="in">↑ Income
                <b>{compactIdr(flow.income)}</b></span>
              <span className="out">↓ Expense
                <b>{compactIdr(flow.expense)}</b></span>
            </div>
            {(() => {
              const days = flowBuckets
                ? cycleDays(flowBuckets, cycle.start, cycle.end) : []
              const weeks = flowBuckets
                ? cycleWeeks(flowBuckets, cycle.start, cycle.end) : []
              return days.length > 2
                ? <FlowBars buckets={days} incomeLabel="Income"
                    expenseLabel="Expense" />
                : weeks.length > 0
                ? <FlowBars buckets={weeks} incomeLabel="Income"
                    expenseLabel="Expense" />
                : <FlowBars incomeLabel="Income" expenseLabel="Expense"
                    buckets={[{ label: 'This cycle',
                      income: flow.income, expense: flow.expense }]} />
            })()}
            <small>Net {compactIdr(flow.net)}</small>
          </>)}
      </section>

      {shownDues.length > 0 && (
      <section className="v3-card" aria-label="Bills due">
          <b className="v3-head-ic"><Icon name="calendar" size={16} /> Bills due</b>
          {shownDues.map((o) => {
            const paid = o.payment_status === 'paid'
            const line = billStatusLine(o, today)
            const inner = (<>
              <CategoryChip name={o.name} size={38} />
              <span className="v3-row-main">
                <span>{o.name}</span>
                <small className={o.overdue ? 'v3-neg'
                  : line.early ? 'qw-bill-early' : undefined}>
                  <span className="qw-bill-status">
                    {paid ? ((o.paid_early_days ?? 0) > 0 ? 'Paid early' : 'Paid') : o.overdue ? 'Overdue'
                      : o.payment_status === 'partial'
                        ? 'Partly paid' : 'Unpaid'}</span>
                  {' · '}{line.text.replace(/^(Paid early|Paid) ?/, '')}
                </small>
              </span>
              <b>{idr(paid
                ? (o.actual_paid_amount ?? o.paid_amount)
                : o.remaining_amount)}</b>
            </>)
            return paid ? (
              <div key={`${o.obligation_id}-${o.date}`}
                className="v3-row qw-bill-paid"
                aria-label={`${o.name} paid`}>
                {inner}
              </div>
            ) : (
              <button key={`${o.obligation_id}-${o.date}`} type="button"
                className="v3-row v3-row-btn"
                aria-label={`Pay ${o.name} ${idr(o.remaining_amount)} due ${fmtDay(o.date)}`}
                onClick={() => onPayObligation(o)}>
                {inner}
              </button>
            )
          })}
        </section>)}

      <section className="v3-card" aria-label="Budget progress">
        <div className="qw-head">
          <b className="v3-head-ic"><Icon name="budget" size={16} />
            Budget Progress</b>
          <button type="button" className="qw-see"
            onClick={onOpenBudget}>
            See details <Icon name="chevronRight" size={16} />
          </button>
        </div>
        {budgetPct === null
          ? <p className="v3-note">No categories have a budget yet.</p>
          : (<>
            <div className="v3-row"><span className="v3-row-main">
              <span>{idr(budgetActual)} of {idr(budgetCeiling)}</span>
              </span><b>{budgetPct}% used</b></div>
            <div className="v3-track" aria-hidden="true"><i
              className={`v3-fill ${budgetActual > budgetCeiling ? 'v3-fill-n' : 'v3-fill-g'}`}
              style={{ width: `${Math.min(100, budgetPct)}%` }} /></div>
            <small>{budgetCeiling - budgetActual >= 0
              ? `${idr(budgetCeiling - budgetActual)} remaining`
              : `${idr(budgetActual - budgetCeiling)} over`}</small>
            {budgeted.slice(0, 3).map((b) => (
              <div key={b.id} className="qw-row-block">
                <div className="qw-row-chip">
                  <CategoryChip name={b.name} size={32} />
                  <span className="v3-row-main"><span>{b.name}</span>
                  </span>
                  <b>{b.ceiling > 0
                    ? `${Math.round((b.actual / b.ceiling) * 100)}%` : ''}</b>
                </div>
                <span className="v3-track" aria-hidden="true"><i
                  className="v3-fill" style={{
                    width: `${Math.min(100, b.ceiling > 0 ? (b.actual / b.ceiling) * 100 : 0)}%`,
                    background: categoryVisual(b.name).bar }} /></span>
              </div>))}
          </>)}
      </section>

      {shownAttention.length > 0 && (
        <section className="v3-card" aria-label="Needs attention">
          <b className="v3-warn v3-head-ic"><Icon name="alert" size={16} /> Needs attention</b>
          {shownAttention.map((a) => {
            const inner = (<>
              <span className="v3-row-main">
                <span>{a.title}</span>
                {a.sub && <small>{a.sub}</small>}
              </span>
              <b className={a.tone ? `v3-${a.tone}` : undefined}>{a.right}</b>
            </>)
            return a.onTap ? (
              <button key={a.key} type="button" className="v3-row v3-row-btn"
                aria-label={a.tapLabel} onClick={a.onTap}>{inner}</button>
            ) : (
              <div key={a.key} className="v3-row">{inner}</div>
            )
          })}
        </section>
      )}

      {(recent.length > 0 || shownDues.length === 0) && (
      <section className="v3-card" aria-label="Recent transactions">
        {recent.length > 0 && (<>
          <b className="v3-head-ic"><Icon name="transactions" size={16} /> Recent transactions</b>
          {recent.map((tx) => {
            const type = tx.tx_type.toUpperCase()
            const amt = Math.max(0, ...tx.movements.map(
              (m) => Math.abs(m.balance_delta)))
            const sign = type === 'EXPENSE' || type === 'LIABILITY_REPAYMENT'
              ? '−' : type === 'INCOME' ? '+' : ''
            return (
              <button key={tx.id} type="button" className="v3-row v3-row-btn"
                aria-label={`Edit transaction ${tx.description || type}`}
                onClick={() => onEditTransaction({
                  id: tx.id, tx_type: type,
                  description: tx.description || type,
                  raw_description: tx.description ?? '',
                  amount: amt, category_id: tx.category_id,
                  category_name: null,
                  allocation_category_id: tx.allocation_category_id ?? null,
                  movements: tx.movements,
                }, tx.tx_date)}>
                <CategoryChip size={38} name={
                  tx.items?.[0]?.category ?? tx.allocation_category
                  ?? tx.description ?? type} />
                <span className="v3-row-main">
                  <span>{tx.description || type.replaceAll('_', ' ')}</span>
                  <small>{fmtDay(tx.tx_date)}</small>
                </span>
                <b className={sign === '−' ? 'v3-neg'
                  : sign === '+' ? 'v3-pos' : undefined}>
                  {sign}{idr(amt)}</b>
              </button>
            )
          })}
        </>)}
        {shownDues.length === 0 && recent.length === 0 && (
          <p className="v3-note">No bills or transactions yet.</p>
        )}
      </section>)}

      <section className="v3-card" aria-label="Accounts">
        <div className="qw-head">
          <b className="v3-head-ic"><Icon name="wallet" size={16} />
            Accounts</b>
          {onOpenAccounts && (
            <button type="button" className="qw-see"
              onClick={onOpenAccounts}>
              See all <Icon name="chevronRight" size={16} />
            </button>)}
        </div>
        {accounts.length === 0
          ? <p className="v3-note">No accounts yet.</p>
          : accounts.slice(0, 5).map((a) => (
            <div key={a.account_id} className="v3-row">
              <CategoryChip name={a.name} size={34} />
              <span className="v3-row-main"><span>{a.name}</span>
                {a.currency === 'USD' && <small>USD (separate)</small>}
              </span>
              <b>{money(a.balance_as_of, a.currency)}</b>
            </div>))}
        {accounts.length > 5 && (
          <small>+ {accounts.length - 5} more accounts</small>)}
      </section>
  </>)
}
