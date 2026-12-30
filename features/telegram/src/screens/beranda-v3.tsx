// Beranda v3 (Fase 2, 30 Dec 2026): mockup v3 = spec.
// Hero saldo tersedia + tren 30 hari + aman per hari; "Perlu
// perhatian" maks 3 (hilang kalau kosong); satu kartu tagihan
// jatuh tempo + transaksi terakhir (tanpa BALANCE_CORRECTION).
// Tidak ada kartu lain. Satu basis waktu: siklus gajian (anchor
// dari budget_config, default 25). Angka dari API summary +
// account-trend read-only; tidak ada angka mockup di sini.
import { useEffect, useRef, useState } from 'react'
import {
  getAccountTrend, type AccountTrend, type CalendarTx,
  type MiniAppSummary, type RecurringOccurrence,
} from '../api'
import { idr, isMasked } from '../privacy'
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
      aria-label={`Available money trend, last 30 days, ${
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
  onPayObligation, onOpenBudget, onOpenReimburse, onEditTransaction }: {
  data: MiniAppSummary
  initData: string
  trend?: AccountTrend | null
  onPayObligation: (occ: RecurringOccurrence) => void
  onOpenBudget: () => void
  onOpenReimburse: () => void
  onEditTransaction: (tx: CalendarTx, date: string) => void
}) {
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
  const shownDues = dues.slice(0, 3)

  return (<>
      <h1 className="v3-halo">Hello, {data.user.first_name}</h1>

      <section className="v3-card v3-hero" aria-label="Available money">
        <div className="v3-hero-head">
          <small className="v3-head-ic"><Icon name="wallet" size={16} /> Available money</small>
          <button type="button" className="v3-info-btn"
            aria-expanded={infoOpen}
            aria-label="How safe per day is calculated"
            onClick={() => setInfoOpen((v) => !v)}>
            <Icon name="info" size={18} />
          </button>
        </div>
        <div className="v3-big">{idr(heroValue)}</div>
        <Trend initData={initData} trend={trend} />
        <small className={aman < 0 ? 'v3-neg' : undefined}>
          Safe per day ±{compactIdr(aman)} · {cycle.sisaHari}{' '}
          day{cycle.sisaHari === 1 ? '' : 's'} to payday
          {billsBeforePayday > 0 ? ' (after bills)' : ''}
        </small>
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

      <section className="v3-card" aria-label="Bills and recent transactions">
        {shownDues.length > 0 && (<>
          <b className="v3-head-ic"><Icon name="calendar" size={16} /> Bills due</b>
          {shownDues.map((o) => (
            <button key={`${o.obligation_id}-${o.date}`} type="button"
              className="v3-row v3-row-btn"
              aria-label={`Pay ${o.name} ${idr(o.remaining_amount)} due ${fmtDay(o.date)}`}
              onClick={() => onPayObligation(o)}>
              <span className="v3-row-main">
                <span>{o.name}</span>
                <small className={o.overdue ? 'v3-neg' : undefined}>
                  {o.overdue
                    ? `${o.days_late} day${o.days_late === 1 ? '' : 's'} overdue · ${fmtDay(o.date)}`
                    : fmtDay(o.date)}
                  {o.payment_status === 'partial' ? ' · partly paid' : ''}
                </small>
              </span>
              <b>{idr(o.remaining_amount)}</b>
            </button>
          ))}
        </>)}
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
      </section>
  </>)
}
