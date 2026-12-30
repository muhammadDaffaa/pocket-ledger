// Insight v3 (Fase 3, 30 Dec 2026): mockup v3 = spec.
// Segmented Arus | Budget | Utang & target, satu layar satu
// pertanyaan, maks 3 kartu. Satu basis waktu: siklus gajian.
// Budget ber-budget vs belum DIPISAH (perbaikan bug 142%:
// pembilang/pembagi hanya kategori ber-ceiling). Angka dari API
// summary + period-comparison + expense-by-category read-only;
// transfer & bayar utang tidak dihitung keluar server-side.
import { useEffect, useState } from 'react'
import {
  getExpenseByCategory, getPeriodComparison, getTransactionHistory,
  type ExpenseByCategory, type MiniAppSummary,
  type PeriodComparison, type TransactionHistoryPage,
} from '../api'
import { idr } from '../privacy'
import { compactIdr } from './beranda-v3'
import './insight-v3.css'

type Seg = 'arus' | 'budget' | 'utang'
const SEGS: { id: Seg; label: string }[] = [
  { id: 'arus', label: 'Arus' },
  { id: 'budget', label: 'Budget' },
  { id: 'utang', label: 'Utang & target' },
]

const pct = (v: number, max: number) =>
  max > 0 ? Math.min(100, Math.max(0, (v / max) * 100)) : 0
const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('id-ID',
      { day: 'numeric', month: 'short', timeZone: 'UTC' })
}

function Bar({ value, max, tone }: {
  value: number; max: number; tone: 'g' | 'n' | 'a' | 'w'
}) {
  return (
    <div className="v3-track" aria-hidden="true">
      <i className={`v3-fill v3-fill-${tone}`}
        style={{ width: `${pct(value, max)}%` }} />
    </div>
  )
}

function Row({ label, sub, right, tone }: {
  label: string; sub?: string; right: string; tone?: string
}) {
  return (
    <div className="v3-row">
      <span className="v3-row-main"><span>{label}</span>
        {sub && <small>{sub}</small>}</span>
      <b className={tone}>{right}</b>
    </div>
  )
}

/* ---------- Arus ---------- */

function Arus({ initData, data, comparison, categories }: {
  initData: string; data: MiniAppSummary
  comparison?: PeriodComparison | null
  categories?: ExpenseByCategory | null
}) {
  const [comp, setComp] = useState(comparison ?? null)
  const [cats, setCats] = useState(categories ?? null)
  const [failed, setFailed] = useState(false)
  const [openCat, setOpenCat] = useState<number | null>(null)
  const [catTx, setCatTx] = useState<TransactionHistoryPage | null>(null)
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

  const cur = comp?.periods?.find((p) => p.is_current)
    ?? comp?.periods?.[comp.periods.length - 1]
  const dayN = comp?.comparison
  const period = data.budget?.period
  const bucket = cats?.buckets?.find((b) => b.is_partial)
    ?? cats?.buckets?.[cats.buckets.length - 1]
  const segs = [...(bucket?.segments ?? [])]
    .filter((s) => s.amount > 0)
    .sort((a, b) => b.amount - a.amount)
  const top = segs.slice(0, 7)
  const rest = segs.slice(7).reduce((s, x) => s + x.amount, 0)
  const totalOut = bucket?.total ?? segs.reduce((s, x) => s + x.amount, 0)

  const tapCat = (id: number | null) => {
    if (id == null) return
    if (openCat === id) { setOpenCat(null); setCatTx(null); return }
    setOpenCat(id); setCatTx(null)
    getTransactionHistory(initData, 1, 5, { categoryId: id })
      .then(setCatTx).catch(() => setCatTx(null))
  }

  if (failed) {
    return <section className="v3-card"><p className="v3-note">
      Insight belum bisa dimuat. Coba lagi nanti.</p></section>
  }
  return (<>
    <section className="v3-card" aria-label="Masuk versus keluar siklus ini">
      <small>{period
        ? `Siklus ${fmtDay(period.start_date)} – ${fmtDay(period.end_date)}`
        : 'Siklus ini'}</small>
      {!cur
        ? <p className="v3-note">Belum cukup data siklus ini.</p>
        : (<>
          <div>
            <Row label="Masuk" right={compactIdr(cur.income)} />
            <Bar value={cur.income}
              max={Math.max(cur.income, cur.expense)} tone="g" />
          </div>
          <div>
            <Row label="Keluar" right={compactIdr(cur.expense)} />
            <Bar value={cur.expense}
              max={Math.max(cur.income, cur.expense)} tone="n" />
          </div>
          <small>{!dayN || dayN.previous_expense == null
            ? 'Banding siklus lalu: belum cukup data'
            : `Hari ke-${dayN.day_n}: keluar ${compactIdr(dayN.current_expense)}`
              + ` vs ${compactIdr(dayN.previous_expense)} siklus lalu`
              + (dayN.delta != null
                ? ` (${dayN.delta > 0 ? 'lebih boros' : dayN.delta < 0
                  ? 'lebih hemat' : 'sama'} ${compactIdr(Math.abs(dayN.delta))})`
                : '')}</small>
        </>)}
    </section>
    <section className="v3-card" aria-label="Uang keluar ke mana">
      <small>Uang keluar ke mana</small>
      {top.length === 0
        ? <p className="v3-note">Belum ada pengeluaran siklus ini.</p>
        : top.map((s) => (
          <div key={s.category_id ?? s.name}>
            <button type="button" className="v3-row v3-row-btn"
              aria-expanded={s.category_id != null
                && openCat === s.category_id}
              onClick={() => tapCat(s.category_id)}>
              <span className="v3-row-main"><span>{s.name}</span></span>
              <b>{compactIdr(s.amount)}
                {totalOut > 0
                  ? ` · ${Math.round((s.amount / totalOut) * 100)}%` : ''}
              </b>
            </button>
            <Bar value={s.amount} max={top[0].amount} tone="a" />
            {s.category_id != null && openCat === s.category_id && (
              <div className="v3-cat-tx">
                {!catTx
                  ? <small>Memuat transaksi…</small>
                  : catTx.items.length === 0
                    ? <small>Belum ada transaksi kategori ini.</small>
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
      {rest > 0 && <Row label="Lainnya" right={compactIdr(rest)} />}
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

function Budget({ data, onAtur }: {
  data: MiniAppSummary; onAtur: () => void
}) {
  const { ber, belum, berActual, berCeiling, belumActual } =
    splitBudget(data)
  const usedPct = berCeiling > 0
    ? Math.round((berActual / berCeiling) * 100) : null
  return (<>
    <section className="v3-card v3-hero"
      aria-label="Kategori yang punya budget">
      <small>Kategori yang punya budget</small>
      <div className="v3-big">{idr(berActual)}</div>
      <small>{berCeiling > 0
        ? `dari ${idr(berCeiling)} (${usedPct}%)`
        : 'Belum ada kategori ber-budget'}</small>
      {berCeiling > 0 && (
        <Bar value={berActual} max={berCeiling}
          tone={berActual > berCeiling ? 'n' : 'g'} />)}
    </section>
    <section className="v3-card" aria-label="Budget per kategori">
      {ber.length === 0
        ? <p className="v3-note">Belum ada budget. Tap Atur untuk mulai.</p>
        : ber.map((p) => {
          const over = p.actual > p.ceiling
          const pc = Math.round((p.actual / p.ceiling) * 100)
          return (
            <div key={p.id}>
              <Row label={p.name} tone={over ? 'v3-neg' : undefined}
                right={over
                  ? `${pc}% · lewat ${compactIdr(p.actual - p.ceiling)}`
                  : `${pc}%`} />
              <Bar value={p.actual} max={p.ceiling}
                tone={over ? 'n' : 'a'} />
            </div>
          )
        })}
      <button type="button" className="v3-row v3-row-btn" onClick={onAtur}>
        <span className="v3-row-main"><span>Atur budget</span></span>
        <b aria-hidden="true">›</b>
      </button>
    </section>
    <section className="v3-card" aria-label="Belum ada budget">
      <small>Belum ada budget · {idr(belumActual)}</small>
      {belum.length === 0
        ? <p className="v3-note">Semua pengeluaran sudah ber-budget.</p>
        : [...belum].sort((a, b) => b.actual - a.actual)
          .slice(0, 5).map((p) => (
            <Row key={p.id} label={p.name} right={idr(p.actual)} />
          ))}
      {belum.length > 5 && <small>+ {belum.length - 5} kategori lainnya</small>}
    </section>
  </>)
}

/* ---------- Utang & target ---------- */

function Utang({ data }: { data: MiniAppSummary }) {
  const pos = data.position
  const dh = data.debt_health
  const items = (dh?.debt_items ?? []).filter((d) => d.owed > 0)
  const alloc = (data.budget?.parents ?? []).filter(
    (p) => p.tx_type === 'ALLOCATION')
  const allocActual = alloc.reduce(
    (s, p) => s + (p.allocation_actual ?? p.actual), 0)
  const allocCeiling = alloc.reduce((s, p) => s + p.ceiling, 0)
  const goals = data.goals ?? []
  return (<>
    <section className="v3-card v3-hero" aria-label="Kekayaan bersih">
      <small>Kekayaan bersih</small>
      <div className="v3-big">{compactIdr(pos.tracked_net_worth)}</div>
      <small>Aset {compactIdr(pos.tracked_assets)} dikurangi utang{' '}
        {compactIdr(pos.tracked_liabilities)}</small>
    </section>
    <section className="v3-card" aria-label="Progres lunas dan limit">
      {items.length === 0
        ? <p className="v3-note">Tidak ada utang tercatat. Mantap.</p>
        : items.map((d) => {
          const inst = d.installment
          const paidPct = inst?.paid_count != null && inst.total_count
            ? (inst.paid_count / inst.total_count) * 100
            : d.remaining_pct != null ? 100 - d.remaining_pct : null
          return (
            <div key={d.account_id ?? d.name}>
              <Row label={d.name}
                sub={inst?.paid_count != null && inst.total_count
                  ? `${inst.paid_count} dari ${inst.total_count} cicilan`
                    + (inst.next_due
                      ? ` · berikut ${fmtDay(inst.next_due)}` : '')
                  : undefined}
                right={paidPct != null
                  ? `lunas ${Math.round(paidPct)}%` : idr(d.owed)} />
              {paidPct != null && (
                <Bar value={paidPct} max={100} tone="g" />)}
              {d.credit_limit != null && d.utilization_pct != null && (
                <>
                  <Row label="Limit terpakai"
                    right={`${Math.round(d.utilization_pct)}%`} />
                  <Bar value={d.owed} max={d.credit_limit} tone="w" />
                </>
              )}
              <small>Sisa {idr(d.owed)}</small>
            </div>
          )
        })}
      {dh?.debt_service_ratio_pct != null && (
        <Row label="Porsi cicilan dari pemasukan"
          right={`${Math.round(dh.debt_service_ratio_pct)}%`} />)}
    </section>
    <section className="v3-card" aria-label="Target dan alokasi">
      {allocCeiling > 0 && (
        <div>
          <Row label="Alokasi siklus ini"
            sub={`${compactIdr(allocActual)} / ${compactIdr(allocCeiling)}`}
            right={`${Math.round((allocActual / allocCeiling) * 100)}%`} />
          <Bar value={allocActual} max={allocCeiling} tone="a" />
        </div>
      )}
      {goals.length === 0 && allocCeiling === 0
        ? <p className="v3-note">Belum ada target tabungan.</p>
        : goals.map((g) => {
          const saved = g.current_saved ?? g.current_amount ?? 0
          const target = g.target_amount ?? 0
          const pc = target > 0 ? (saved / target) * 100 : null
          return (
            <div key={g.id}>
              <Row label={g.name}
                sub={target > 0
                  ? `${compactIdr(saved)} / ${compactIdr(target)}`
                  : 'Target belum diatur'}
                right={pc != null
                  ? `${pc < 1 ? pc.toFixed(1).replace('.', ',')
                    : Math.round(pc)}%`
                  : compactIdr(saved)} />
              {pc != null && <Bar value={saved} max={target} tone="a" />}
            </div>
          )
        })}
    </section>
  </>)
}

export default function InsightV3({ data, initData, comparison,
  categories, onAturBudget }: {
  data: MiniAppSummary
  initData: string
  comparison?: PeriodComparison | null
  categories?: ExpenseByCategory | null
  onAturBudget: () => void
}) {
  const [seg, setSeg] = useState<Seg>('arus')
  return (
    <div className="v3-insight">
      <h1 className="v3-halo">Insight</h1>
      <div className="v3-seg" role="tablist" aria-label="Bagian insight">
        {SEGS.map((s) => (
          <button key={s.id} type="button" role="tab"
            aria-selected={seg === s.id}
            className={seg === s.id ? 'on' : ''}
            onClick={() => setSeg(s.id)}>{s.label}</button>
        ))}
      </div>
      {seg === 'arus' && (
        <Arus initData={initData} data={data}
          comparison={comparison} categories={categories} />)}
      {seg === 'budget' && <Budget data={data} onAtur={onAturBudget} />}
      {seg === 'utang' && <Utang data={data} />}
    </div>
  )
}
