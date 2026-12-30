// Journey v2 (Fase 5 part B, 30 Dec 2026): layar dividen v3,
// Bahasa Indonesia, token v3, tanpa emoji. Menggantikan
// DividendCard lama di App; file lama dipertahankan untuk test
// lama. RECEIVED / EXPECTED / ESTIMATE selalu terpisah dan
// berlabel; harga/jadwal tanpa data terverifikasi tampil
// "belum ada data", tidak pernah diisi angka tebakan. Catat
// dividen tetap draft -> tinjau -> Confirm (tidak auto-write).
import { useMemo, useState } from 'react'
import {
  createDividend, markDividendReceived, setDividendTarget,
  stockbitImportConfirm, stockbitImportDraft,
  type DividendSummary, type StockbitDraft,
} from '../api'
import { idr, idrRaw, isMasked } from '../privacy'
import { useToast } from '../toast'
import { Sheet } from '../components'
import './journey-v3.css'

type Account = {
  name: string; subtype?: string; balance_as_of: number
  currency?: string
}
export type JourneyV3Props = {
  initData: string; dividend: DividendSummary; isTest: boolean
  investmentCapital?: number; accounts?: Account[]
  onChanged: () => void
}

const fmtDate = (iso: string | null) => {
  if (!iso) return 'belum ada data'
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('id-ID',
        { day: 'numeric', month: 'short', year: 'numeric' })
}
const pct1 = (n: number) =>
  `${n.toLocaleString('id-ID', { maximumFractionDigits: 1 })}%`
const moneyNative = (n: number | null, currency: string) => {
  if (n === null) return 'belum ada data'
  if (isMasked()) return currency === 'USD' ? '$••••' : 'Rp••••••'
  return currency === 'USD'
    ? `${n < 0 ? '-' : ''}$${Math.abs(n).toLocaleString('en-US',
        { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : idrRaw(Math.round(n))
}

/** Tangga dividen (logika Fase 1, sama dengan computeLadder di
 *  DividendCard): modal investasi API x yield, langkah
 *  100rb/1jt/10jt/target. Perkiraan, bukan janji. */
export function computeLadderV3(capital: number, yieldPct: number,
  target: number | null) {
  const estAnnual = capital * yieldPct / 100
  const steps = [100_000, 1_000_000, 10_000_000,
    ...(target && target > 10_000_000 ? [target] : [])]
  return steps.map((step) => ({
    step, estAnnual,
    progress: step > 0 ? Math.min(100, estAnnual / step * 100) : 0,
    reached: estAnnual >= step,
    capitalNeeded: yieldPct > 0 ? step / (yieldPct / 100) : 0,
    shortfall: Math.max(0,
      (yieldPct > 0 ? step / (yieldPct / 100) : 0) - capital),
  }))
}

/** Level passive income per hari (perkiraan dari modal x yield). */
export const PASSIVE_LEVELS = [
  { name: 'Permen', perDay: 2_000 },
  { name: 'Parkir', perDay: 5_000 },
  { name: 'Kopi', perDay: 15_000 },
  { name: 'Makan siang', perDay: 50_000 },
] as const

export function passiveLevel(estAnnual: number, capital: number,
  yieldPct: number) {
  const perDay = estAnnual / 365
  const reached = [...PASSIVE_LEVELS].reverse()
    .find((l) => perDay >= l.perDay) ?? null
  const next = PASSIVE_LEVELS.find((l) => perDay < l.perDay) ?? null
  const capitalForNext = next && yieldPct > 0
    ? next.perDay * 365 / (yieldPct / 100) : 0
  return {
    perDay, perHour: perDay / 24, perMonth: estAnnual / 12,
    perYear: estAnnual, reached, next,
    shortfallCapital: next
      ? Math.max(0, capitalForNext - capital) : 0,
  }
}

export const SCENARIOS = [
  { id: 'bearish', name: 'Bearish', growthPct: -5, yieldPct: 3 },
  { id: 'moderat', name: 'Moderat', growthPct: 8, yieldPct: 5 },
  { id: 'bullish', name: 'Bullish', growthPct: 14, yieldPct: 6 },
] as const
export type ScenarioId = typeof SCENARIOS[number]['id']

/** Forecast compound bulanan: modal awal dari akun investasi API
 *  + setoran bulanan, return tahunan skenario. Perkiraan. */
export function forecast(initial: number, monthlyDeposit: number,
  years: number, growthPct: number, yieldPct: number) {
  const months = years * 12
  const r = Math.pow(1 + growthPct / 100, 1 / 12) - 1
  let value = initial
  for (let i = 0; i < months; i++) value = value * (1 + r) + monthlyDeposit
  const deposited = initial + monthlyDeposit * months
  return {
    value, deposited, gain: value - deposited,
    dividendYear: value * yieldPct / 100,
  }
}

/** Bulan sampai perkiraan dividen tahunan mencapai target
 *  (skenario Moderat + setoran tertentu); null bila > 50 tahun
 *  atau target tidak ada. */
export function monthsToTarget(initial: number, monthlyDeposit: number,
  targetAnnualDividend: number | null, growthPct = 8, yieldPct = 5) {
  if (!targetAnnualDividend || targetAnnualDividend <= 0) return null
  const r = Math.pow(1 + growthPct / 100, 1 / 12) - 1
  let value = initial
  for (let m = 0; m <= 600; m++) {
    if (value * yieldPct / 100 >= targetAnnualDividend) return m
    value = value * (1 + r) + monthlyDeposit
  }
  return null
}

const BAR_COLORS = ['var(--j3-c1)', 'var(--j3-c2)', 'var(--j3-c3)',
  'var(--j3-c4)', 'var(--j3-c5)', 'var(--j3-c6)']
const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun',
  'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']

type Draft = {
  ticker: string; amount: string; status: 'EXPECTED' | 'RECEIVED'
  cumDate: string; payDate: string; receivedDate: string; note: string
}
const EMPTY: Draft = {
  ticker: '', amount: '', status: 'EXPECTED',
  cumDate: '', payDate: '', receivedDate: '', note: '',
}

function Seg<T extends string | number>({ label, value, options,
  onChange }: {
  label: string; value: T
  options: { id: T; label: string }[]
  onChange: (v: T) => void
}) {
  return (
    <div className="j3-seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.id)} type="button"
          aria-pressed={value === o.id}
          className={value === o.id ? 'on' : ''}
          onClick={() => onChange(o.id)}>{o.label}</button>
      ))}
    </div>
  )
}

function Bar({ value, warn }: { value: number; warn?: boolean }) {
  return (
    <div className="j3-bar" role="presentation">
      <div className={warn ? 'j3-bar-fill warn' : 'j3-bar-fill'}
        style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  )
}

export default function JourneyV3({ initData, dividend, isTest,
  investmentCapital = 0, accounts = [], onChanged }: JourneyV3Props) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [review, setReview] = useState(false)
  const [targetInput, setTargetInput] = useState<string | null>(null)
  const [pendingReceive, setPendingReceive] = useState<
    { id: number; ticker: string; amount: number } | null>(null)
  const [period, setPeriod] = useState<'hari' | 'bulan' | 'tahun'>('hari')
  const [selMonth, setSelMonth] = useState<string | null>(null)
  const [scenario, setScenario] = useState<ScenarioId>('moderat')
  const [horizon, setHorizon] = useState(5)
  const [deposit, setDeposit] = useState(1_000_000)

  const idrGroups = dividend.holdings.groups
    .filter((g) => g.currency === 'IDR')
  const usdGroups = dividend.holdings.groups
    .filter((g) => g.currency !== 'IDR')
  const verifiedCost = idrGroups
    .reduce((a, g) => a + g.priced_cost_basis, 0)
  const yoc = verifiedCost > 0 ? idrGroups.flatMap((g) => g.items)
    .filter((i) => i.dividend_yield_on_cost_percent != null
      && i.cost_basis > 0)
    .reduce((a, i) => a
      + (i.dividend_yield_on_cost_percent ?? 0) * i.cost_basis, 0)
    / verifiedCost : 0
  const yieldPct = yoc > 0 ? Math.round(yoc * 10) / 10 : 5
  const yieldLabel = yoc > 0
    ? `yield on cost terverifikasi ${pct1(yieldPct)}`
    : 'asumsi yield 5%'
  const estAnnual = investmentCapital * yieldPct / 100
  const passive = passiveLevel(estAnnual, investmentCapital, yieldPct)
  const ladder = computeLadderV3(investmentCapital, yieldPct,
    dividend.target_idr)
  const nextStep = ladder.find((r) => !r.reached)

  // 1) Target tahunan.
  const target = dividend.target_idr
  const received = dividend.received_ytd_idr
  const targetPct = target && target > 0 ? received / target * 100 : null
  const estYearTotal = received + dividend.expected_total_idr

  // 3) Batang 12 bulan RECEIVED, warna per saham top5 + Lainnya.
  const journey = dividend.journey
  const tickerTotals = useMemo(() => {
    const totals = new Map<string, number>()
    for (const t of journey?.tickers ?? []) {
      totals.set(t.ticker, (totals.get(t.ticker) ?? 0) + t.total_idr)
    }
    if (!totals.size) {
      for (const m of journey?.monthly ?? []) {
        for (const s of m.segments ?? []) {
          totals.set(s.ticker,
            (totals.get(s.ticker) ?? 0) + s.amount_idr)
        }
      }
    }
    return [...totals].map(([ticker, total]) => ({ ticker, total }))
      .sort((a, b) => b.total - a.total)
  }, [journey])
  const topTickers = tickerTotals.slice(0, 5).map((t) => t.ticker)
  const colorOf = (name: string) => name === 'Lainnya'
    ? BAR_COLORS[5]
    : BAR_COLORS[Math.max(0, topTickers.indexOf(name)) % 5]
  const months12 = useMemo(() => {
    const byMonth = new Map((journey?.monthly ?? [])
      .map((m) => [m.month, m]))
    const lastKey = [...byMonth.keys()].sort().pop()
    const now = new Date()
    const end = lastKey
      ? new Date(`${lastKey}-01T00:00:00`)
      : new Date(now.getFullYear(), now.getMonth(), 1)
    return Array.from({ length: 12 }, (_, i) => {
      const d = new Date(end.getFullYear(),
        end.getMonth() - (11 - i), 1)
      const key = `${d.getFullYear()}-`
        + `${String(d.getMonth() + 1).padStart(2, '0')}`
      const m = byMonth.get(key)
      const segMap = new Map<string, number>()
      for (const s of m?.segments ?? []) {
        const name = topTickers.includes(s.ticker)
          ? s.ticker : 'Lainnya'
        segMap.set(name, (segMap.get(name) ?? 0) + s.amount_idr)
      }
      if (m && !m.segments?.length && m.amount_idr > 0) {
        segMap.set('Lainnya', m.amount_idr)
      }
      return {
        key, label: MONTH_SHORT[d.getMonth()],
        year: d.getFullYear(), total: m?.amount_idr ?? 0,
        segments: [...segMap].map(([name, amount]) => ({ name, amount }))
          .sort((a, b) => b.amount - a.amount),
      }
    })
    // topTickers turunan tickerTotals; cukup journey sebagai basis.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [journey, tickerTotals])
  const maxMonth = Math.max(1, ...months12.map((m) => m.total))
  const selectedMonth = months12.find((m) => m.key === selMonth)

  // 4) Kesehatan sumber dividen.
  const totalReceivedAll = journey?.total_received_idr
    ?? tickerTotals.reduce((a, t) => a + t.total, 0)
  const largest = tickerTotals[0] ?? null
  const largestShare = largest && totalReceivedAll > 0
    ? largest.total / totalReceivedAll * 100 : null
  const sourceCount = tickerTotals.filter((t) => t.total > 0).length

  // 5) Komposisi: saham / RDPU / kas RDN (IDR), US terpisah.
  const savingsItems = dividend.savings?.items ?? []
  const classify = (name: string, label: string, currency: string) => {
    const s = `${name} ${label}`.toLowerCase()
    if (currency !== 'IDR') return 'us'
    if (/rdpu|reksa/.test(s)) return 'rdpu'
    if (/rdn|kas|settlement/.test(s)) return 'kas'
    return 'saham'
  }
  const comp = { saham: 0, rdpu: 0, kas: 0, us: 0 }
  if (savingsItems.length) {
    for (const s of savingsItems) {
      comp[classify(s.name, s.label, s.currency)] += s.balance
    }
  } else {
    for (const a of accounts) {
      if (a.subtype !== 'investment' && !/rdn|rdpu/i.test(a.name)) continue
      comp[classify(a.name, '', a.currency ?? 'IDR')] += a.balance_as_of
    }
  }
  const compIdrTotal = comp.saham + comp.rdpu + comp.kas
  const compRows = [
    { name: 'Saham (modal tercatat)', value: comp.saham },
    { name: 'RDPU', value: comp.rdpu },
    { name: 'Kas RDN', value: comp.kas },
  ]

  // Kondisi porto + forecast.
  const marketValue = idrGroups.reduce(
    (a, g) => a + g.priced_market_value, 0)
  const missingPrices = idrGroups.reduce(
    (a, g) => a + g.missing_price_count, 0)
  const hasMarket = verifiedCost > 0 && marketValue > 0
  const maxAlloc = Math.max(0, ...idrGroups.flatMap((g) =>
    g.items.map((i) => i.allocation_percent ?? 0)))
  const scen = SCENARIOS.find((s) => s.id === scenario) ?? SCENARIOS[1]
  const fc = forecast(investmentCapital, deposit, horizon,
    scen.growthPct, scen.yieldPct)
  const fcExtraDeposit = forecast(investmentCapital, deposit + 500_000,
    horizon, 8, 5)
  const fcBaseModerat = forecast(investmentCapital, deposit, horizon, 8, 5)
  const fcBullish = forecast(investmentCapital, deposit, horizon, 14, 6)
  const monthsTarget = monthsToTarget(investmentCapital, deposit, target)

  // Insight maks 4.
  const rdn = accounts.find((a) => /rdn/i.test(a.name)
    && a.balance_as_of > 0)
  const negative = accounts.filter((a) => a.balance_as_of < 0)
  const missingDiv = idrGroups.reduce(
    (a, g) => a + (g.missing_dividend_count ?? 0), 0)
  const overdue = dividend.next_dividend?.overdue ? 1 : 0
  const insights = [
    ...(negative.length ? [{ t: 'Saldo negatif',
      d: `${negative.map((a) => a.name).join(', ')} perlu koreksi` }] : []),
    ...(missingDiv + overdue > 0 ? [{ t: 'Dividen belum tercatat',
      d: `${missingDiv + overdue} catatan perlu dicek` }] : []),
    ...(rdn ? [{ t: 'Kas RDN menganggur',
      d: `${idr(rdn.balance_as_of)} belum terinvestasi` }] : []),
    ...(largestShare !== null && largestShare > 25
      ? [{ t: 'Sumber dividen terkonsentrasi',
          d: `${largest?.ticker} menyumbang ${pct1(largestShare)} dividen diterima` }] : []),
    ...(nextStep ? [{ t: 'Tangga berikutnya',
      d: `${idr(nextStep.step)}/tahun, kurang modal sekitar ${idr(nextStep.shortfall)} (perkiraan)` }] : []),
  ].slice(0, 4)

  async function receive(id: number, ticker: string, amount: number) {
    if (busy) return
    setBusy(`recv-${id}`)
    try {
      const r = await markDividendReceived(initData, id)
      toast.success(r.already_received
        ? `Dividen ${ticker} sudah tercatat diterima, tidak dobel.`
        : `Dividen ${ticker} ${idrRaw(amount)} tercatat diterima.`)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menandai dividen ${ticker} diterima: `
        + `${e instanceof Error ? e.message : 'error tidak diketahui'}. `
        + 'Tidak ada yang berubah.')
    } finally { setBusy('') }
  }

  const draftAmount = draft
    ? Number(draft.amount.replace(/[^\d]/g, '')) : 0
  const draftValid = !!draft && draft.ticker.trim() !== ''
    && draftAmount > 0
    && (draft.status === 'EXPECTED' || draft.receivedDate !== '')

  async function saveDraft() {
    if (!draft || busy) return
    setBusy('save')
    try {
      await createDividend(initData, {
        ticker: draft.ticker.trim().toUpperCase(),
        amount_idr: draftAmount,
        status: draft.status,
        cum_date: draft.cumDate || null,
        pay_date: draft.payDate || null,
        received_date: draft.status === 'RECEIVED'
          ? (draft.receivedDate || null) : null,
        note: draft.note.trim() || null,
      })
      toast.success(`Dividen ${draft.ticker.trim().toUpperCase()} `
        + `${idrRaw(draftAmount)} tercatat (${draft.status}).`)
      setDraft(null); setReview(false)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menyimpan dividen: `
        + `${e instanceof Error ? e.message : 'error tidak diketahui'}. `
        + 'Draft tetap di sini.')
    } finally { setBusy('') }
  }

  async function saveTarget() {
    if (targetInput === null || busy) return
    const value = Number(targetInput.replace(/[^\d]/g, ''))
    if (!value) { toast.error('Target harus lebih dari 0.'); return }
    setBusy('target')
    try {
      await setDividendTarget(initData, value)
      toast.success(`Target dividen ${idrRaw(value)} tersimpan.`)
      setTargetInput(null)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menyimpan target: `
        + `${e instanceof Error ? e.message : 'error tidak diketahui'}.`)
    } finally { setBusy('') }
  }

  const passiveValue = period === 'hari' ? passive.perDay
    : period === 'bulan' ? passive.perMonth : passive.perYear

  return (
    <div className="j3">
      <header className="j3-head">
        <h2>Journey</h2>
        {isTest && <span className="j3-badge warn">TEST DUMMY</span>}
      </header>
      <p className="j3-note">
        Diterima (RECEIVED) berbeda dari terjadwal (EXPECTED) dan
        perkiraan (ESTIMATE). Ketiganya tidak pernah dijumlahkan
        tanpa label.
      </p>

      {/* 1) Target tahunan */}
      <section className="j3-card j3-hero" aria-label="Target dividen tahunan">
        <div className="j3-card-head">
          <h3>Target dividen {dividend.year}</h3>
          <span className="j3-badge">RECEIVED</span>
        </div>
        <p className="j3-sub">Sudah diterima tahun ini</p>
        <strong className="j3-big">{idr(received)}</strong>
        {target ? (<>
          <Bar value={targetPct ?? 0} />
          <div className="j3-rows">
            <div className="j3-row"><span>Target setahun</span>
              <b>{idr(target)}</b></div>
            <div className="j3-row"><span>Tercapai</span>
              <b>{pct1(targetPct ?? 0)}</b></div>
            <div className="j3-row"><span>Sisa menuju target</span>
              <b>{idr(Math.max(0, target - received))}</b></div>
          </div>
        </>) : (
          <p className="j3-note">Target tahunan belum diatur.</p>
        )}
        <div className="j3-rows">
          <div className="j3-row">
            <span>Terjadwal belum diterima (EXPECTED)</span>
            <b>{idr(dividend.expected_total_idr)}</b></div>
          <div className="j3-row">
            <span>Perkiraan total tahun ini (ESTIMATE)</span>
            <b>{idr(estYearTotal)}</b></div>
        </div>
        <p className="j3-note">
          Perkiraan total = diterima + terjadwal, hanya bila semua
          jadwal benar-benar dibayar. Bukan janji.
        </p>
        {targetInput === null ? (
          <button type="button" className="j3-btn ghost"
            onClick={() => setTargetInput(target ? String(target) : '')}>
            {target ? 'Ubah target' : 'Atur target'}</button>
        ) : (
          <div className="j3-inline-form">
            <input value={targetInput} inputMode="numeric"
              aria-label="Target dividen (Rp)" placeholder="5000000"
              onChange={(e) => setTargetInput(e.target.value)} />
            <button type="button" className="j3-btn ghost"
              onClick={() => setTargetInput(null)}>Batal</button>
            <button type="button" className="j3-btn" disabled={busy !== ''}
              onClick={saveTarget}>Simpan target</button>
          </div>
        )}
      </section>

      {/* 2) Passive income */}
      <section className="j3-card" aria-label="Passive income perkiraan">
        <div className="j3-card-head">
          <h3>Passive income</h3>
          <span className="j3-badge">ESTIMATE</span>
        </div>
        <Seg label="Periode passive income" value={period}
          onChange={setPeriod}
          options={[
            { id: 'hari', label: 'Hari' },
            { id: 'bulan', label: 'Bulan' },
            { id: 'tahun', label: 'Tahun' },
          ]} />
        <strong className="j3-big">{idr(Math.round(passiveValue))}</strong>
        <p className="j3-sub">
          per {period} · sekitar {idr(Math.round(passive.perHour))} per jam
        </p>
        <p className="j3-note">
          Perkiraan dari modal investasi {idr(investmentCapital)} x{' '}
          {yieldLabel} = {idr(Math.round(estAnnual))}/tahun.
          Diterima nyata tahun ini: {idr(received)} (RECEIVED).
        </p>
        <ul className="j3-levels">
          {PASSIVE_LEVELS.map((l) => {
            const hit = passive.perDay >= l.perDay
            const isNext = passive.next?.name === l.name
            return (
              <li key={l.name} className={hit ? 'hit' : isNext ? 'next' : ''}>
                <span>{l.name}</span>
                <small>{idr(l.perDay)}/hari</small>
                <b>{hit ? 'Tercapai (perkiraan)'
                  : isNext
                    ? `kurang modal sekitar ${idr(Math.round(passive.shortfallCapital))}`
                    : 'Belum'}</b>
              </li>
            )
          })}
        </ul>
        {passive.reached && !passive.next && (
          <p className="j3-note">Semua level tercapai menurut perkiraan.</p>)}
      </section>

      {/* 3) Batang dividen 12 bulan */}
      <section className="j3-card" aria-label="Dividen diterima 12 bulan">
        <div className="j3-card-head">
          <h3>Dividen diterima 12 bulan</h3>
          <span className="j3-badge">RECEIVED</span>
        </div>
        <div className="j3-bars" role="group"
          aria-label="Batang dividen per bulan, ketuk bulan untuk detail">
          {months12.map((m) => (
            <button key={m.key} type="button" className="j3-barcol"
              aria-pressed={selMonth === m.key}
              aria-label={`${m.label} ${m.year}: diterima ${idr(m.total)}`}
              onClick={() => setSelMonth(
                selMonth === m.key ? null : m.key)}>
              <span className="j3-barstack">
                {m.total > 0 ? m.segments.map((s) => (
                  <span key={s.name} className="j3-segbar"
                    style={{
                      height: `${Math.max(3, s.amount / maxMonth * 100)}%`,
                      background: colorOf(s.name),
                    }} />
                )) : <span className="j3-dot" aria-hidden="true" />}
              </span>
              <small>{m.label}</small>
            </button>
          ))}
        </div>
        {tickerTotals.length > 0 && (
          <ul className="j3-legend">
            {[...topTickers,
              ...(tickerTotals.length > 5 ? ['Lainnya'] : [])]
              .map((name) => {
                const total = name === 'Lainnya'
                  ? tickerTotals.slice(5)
                      .reduce((a, t) => a + t.total, 0)
                  : tickerTotals.find((t) => t.ticker === name)?.total ?? 0
                return (
                  <li key={name}>
                    <span className="j3-swatch"
                      style={{ background: colorOf(name) }} />
                    {name} <b>{idr(total)}</b>
                    {totalReceivedAll > 0
                      && <small> {pct1(total / totalReceivedAll * 100)}</small>}
                  </li>
                )
              })}
          </ul>
        )}
        {selectedMonth ? (
          <p className="j3-note" aria-live="polite">
            <b>{selectedMonth.label} {selectedMonth.year}</b> diterima{' '}
            <b>{idr(selectedMonth.total)}</b>
            {selectedMonth.segments.map((s) => (
              <span key={s.name}> · {s.name} {idr(s.amount)}</span>
            ))}
            {selectedMonth.total === 0 && ' · bulan kosong'}
          </p>
        ) : (
          <p className="j3-note">
            Warna per saham (5 teratas + Lainnya). Bulan kosong
            tampil sebagai titik. Ketuk bulan untuk detail.
            Total diterima tercatat: {idr(totalReceivedAll)}.
          </p>
        )}
      </section>

      {/* 4) Kesehatan sumber dividen */}
      <section className="j3-card" aria-label="Kesehatan sumber dividen">
        <div className="j3-card-head"><h3>Kesehatan dividen</h3></div>
        {largest && largestShare !== null ? (<>
          <div className="j3-rows">
            <div className="j3-row">
              <span>Sumber terbesar: {largest.ticker}</span>
              <b className={largestShare > 25 ? 'j3-warn' : ''}>
                {pct1(largestShare)}</b></div>
          </div>
          <Bar value={largestShare} warn={largestShare > 25} />
          {largestShare > 25 && (
            <p className="j3-note j3-warn">
              Peringatan: satu sumber di atas 25% dividen diterima.
            </p>)}
          <div className="j3-rows">
            <div className="j3-row"><span>Jumlah sumber dividen</span>
              <b>{sourceCount} saham</b></div>
            <div className="j3-row">
              <span>Diversifikasi</span>
              <b>{sourceCount >= 5 ? 'Cukup tersebar'
                : sourceCount >= 3 ? 'Mulai tersebar' : 'Masih sempit'}</b>
            </div>
          </div>
          <p className="j3-note">
            Simulasi: bila dividen {largest.ticker} turun 50%,
            total diterima turun sekitar{' '}
            {idr(Math.round(largest.total / 2))} menjadi{' '}
            {idr(Math.round(totalReceivedAll - largest.total / 2))}{' '}
            ({pct1(largestShare / 2)} lebih rendah). Simulasi,
            bukan prediksi.
          </p>
        </>) : (
          <p className="j3-note">
            Belum ada dividen diterima tercatat, kesehatan sumber
            belum bisa dinilai.
          </p>
        )}
      </section>

      {/* 5) Komposisi portofolio */}
      <section className="j3-card" aria-label="Komposisi portofolio">
        <div className="j3-card-head"><h3>Komposisi portofolio</h3></div>
        {compIdrTotal > 0 || comp.us !== 0 ? (<>
          {compRows.map((r) => (
            <div key={r.name} className="j3-comp">
              <div className="j3-row"><span>{r.name}</span>
                <b>{idr(Math.round(r.value))}
                  {compIdrTotal > 0
                    && <small> · {pct1(r.value / compIdrTotal * 100)}</small>}
                </b></div>
              <Bar value={compIdrTotal > 0
                ? r.value / compIdrTotal * 100 : 0} />
            </div>
          ))}
          <div className="j3-rows">
            <div className="j3-row"><span>Total IDR tercatat</span>
              <b>{idr(Math.round(compIdrTotal))}</b></div>
            <div className="j3-row"><span>US (terpisah)</span>
              <b>{comp.us !== 0
                ? moneyNative(comp.us, 'USD') : 'belum ada data'}</b></div>
          </div>
          <p className="j3-note">
            Porsi dihitung dari total IDR tercatat. Nilai US tidak
            dikonversi ke IDR tanpa kurs terverifikasi.
          </p>
        </>) : (
          <p className="j3-note">Komposisi belum ada data.</p>
        )}
      </section>

      {/* 6) Detail per saham */}
      <section className="j3-card" aria-label="Detail per saham">
        <div className="j3-card-head"><h3>Detail per saham</h3></div>
        {dividend.holdings.groups.every((g) => !g.items.length) && (
          <p className="j3-note">Belum ada data kepemilikan saham.</p>)}
        {dividend.holdings.groups.map((g) => (
          <div key={g.currency}>
            {g.items.map((h) => {
              const divYield = h.dividend_received !== null
                && h.market_value !== null && h.market_value > 0
                ? h.dividend_received / h.market_value * 100 : null
              const schedule = dividend.next
                .find((n) => n.ticker === h.ticker)
              return (
                <article key={`${h.market}-${h.ticker}`}
                  className="j3-holding">
                  <div className="j3-row">
                    <b>{h.ticker}</b>
                    <span>{h.allocation_percent === null
                      ? 'porsi belum ada data'
                      : `porsi ${pct1(h.allocation_percent)}`}</span>
                  </div>
                  <div className="j3-grid">
                    <div><small>Modal</small>
                      <b>{moneyNative(h.cost_basis, h.currency)}</b></div>
                    <div><small>Yield on cost</small>
                      <b>{h.dividend_yield_on_cost_percent === null
                        ? 'belum ada data'
                        : pct1(h.dividend_yield_on_cost_percent)}</b></div>
                    <div><small>Dividend yield</small>
                      <b>{divYield === null
                        ? 'belum ada data' : pct1(divYield)}</b></div>
                    <div><small>Dividen diterima</small>
                      <b>{h.dividend_received === null
                        ? 'belum ada data'
                        : moneyNative(h.dividend_received,
                            h.currency)}</b></div>
                    <div><small>Floating P/L</small>
                      <b className={h.growth === null ? ''
                        : h.growth > 0 ? 'j3-pos'
                        : h.growth < 0 ? 'j3-neg' : ''}>
                        {h.growth === null ? 'belum ada data'
                          : `${moneyNative(h.growth, h.currency)}`
                            + (h.growth_percent === null ? ''
                              : ` (${pct1(h.growth_percent)})`)}</b></div>
                    <div><small>Total return</small>
                      <b>{h.total_return === null ? 'belum ada data'
                        : `${moneyNative(h.total_return, h.currency)}`
                          + (h.total_return_percent === null ? ''
                            : ` (${pct1(h.total_return_percent)})`)}</b></div>
                  </div>
                  <p className="j3-note">
                    {h.last_price === null
                      ? 'Harga pasar belum ada data terverifikasi.'
                      : `Harga ${moneyNative(h.last_price, h.currency)}`
                        + ` per ${fmtDate(h.price_date)}`
                        + (h.source_note
                          ? ` · sumber: ${h.source_note}` : '')}
                    {' · '}
                    {schedule
                      ? `Jadwal EXPECTED: cum ${fmtDate(schedule.cum_date)}`
                        + `, bayar ${fmtDate(schedule.pay_date)}`
                      : 'Jadwal dividen berikutnya belum ada data.'}
                  </p>
                </article>
              )
            })}
          </div>
        ))}
        {usdGroups.length > 0 && (
          <p className="j3-note">
            Saham US ditampilkan dalam USD, terpisah dari IDR.
          </p>)}
      </section>

      {/* Kondisi porto (di atas forecast) */}
      <section className="j3-card" aria-label="Kondisi portofolio">
        <div className="j3-card-head"><h3>Kondisi porto</h3></div>
        <div className="j3-rows">
          <div className="j3-row"><span>Modal investasi (akun API)</span>
            <b>{idr(investmentCapital)}</b></div>
          <div className="j3-row"><span>Nilai pasar saham IDR</span>
            <b>{hasMarket
              ? `${idr(Math.round(marketValue))}`
                + (missingPrices > 0
                  ? ` (sebagian, ${missingPrices} harga belum ada data)`
                  : '')
              : 'belum ada data'}</b></div>
          <div className="j3-row"><span>Porsi posisi terbesar</span>
            <b>{maxAlloc > 0 ? pct1(maxAlloc) : 'belum ada data'}</b></div>
          {hasMarket && (
            <div className="j3-row">
              <span>Simulasi pasar turun 20%</span>
              <b>{idr(Math.round(marketValue * 0.8))}
                <small> · turun {idr(Math.round(marketValue * 0.2))}</small>
              </b></div>
          )}
        </div>
        <p className="j3-note">
          Naikkan setoran vs pasar bagus ({horizon} tahun,
          perkiraan): tambah setoran Rp500.000/bulan pada skenario
          Moderat menghasilkan sekitar{' '}
          {idr(Math.round(fcExtraDeposit.value - fcBaseModerat.value))}{' '}
          lebih banyak; pasar Bullish dengan setoran sama
          menghasilkan sekitar{' '}
          {idr(Math.round(fcBullish.value - fcBaseModerat.value))}{' '}
          lebih banyak dari Moderat. Setoran ada di kendalimu,
          pasar tidak.
        </p>
        <p className="j3-note">
          {target
            ? monthsTarget === null
              ? 'Target dividen tahunan belum tercapai dalam 50 tahun pada skenario Moderat dengan setoran terpilih (perkiraan).'
              : monthsTarget === 0
                ? 'Perkiraan dividen tahunan sudah mencapai target pada skenario Moderat.'
                : `Lama mencapai target dividen tahunan: sekitar ${monthsTarget} bulan pada skenario Moderat dengan setoran ${idr(deposit)}/bulan (perkiraan).`
            : 'Lama mencapai target belum bisa dihitung karena target belum diatur.'}
        </p>
      </section>

      {/* Forecast 3 skenario */}
      <section className="j3-card" aria-label="Perkiraan pertumbuhan">
        <div className="j3-card-head">
          <h3>Perkiraan pertumbuhan</h3>
          <span className="j3-badge">ESTIMATE</span>
        </div>
        <Seg label="Skenario" value={scenario} onChange={setScenario}
          options={SCENARIOS.map((s) => ({
            id: s.id,
            label: `${s.name} ${s.growthPct > 0 ? '+' : ''}${s.growthPct}%`,
          }))} />
        <Seg label="Horizon" value={horizon} onChange={setHorizon}
          options={[1, 3, 5, 10].map((y) => ({
            id: y, label: `${y} tahun`,
          }))} />
        <Seg label="Setoran per bulan" value={deposit}
          onChange={setDeposit}
          options={[500_000, 1_000_000, 2_000_000].map((d) => ({
            id: d, label: `${idr(d)}/bln`,
          }))} />
        <strong className="j3-big">{idr(Math.round(fc.value))}</strong>
        <p className="j3-sub">
          perkiraan nilai setelah {horizon} tahun · skenario{' '}
          {scen.name} (tumbuh {scen.growthPct}%/tahun, yield{' '}
          {scen.yieldPct}%)
        </p>
        <div className="j3-rows">
          <div className="j3-row"><span>Modal awal (akun investasi)</span>
            <b>{idr(investmentCapital)}</b></div>
          <div className="j3-row"><span>Total disetor</span>
            <b>{idr(Math.round(fc.deposited))}</b></div>
          <div className="j3-row"><span>Hasil perkiraan</span>
            <b className={fc.gain < 0 ? 'j3-neg' : 'j3-pos'}>
              {idr(Math.round(fc.gain))}</b></div>
          <div className="j3-row">
            <span>Perkiraan dividen setahun di akhir horizon</span>
            <b>{idr(Math.round(fc.dividendYear))}</b></div>
        </div>
        <p className="j3-note">
          Compound bulanan dari modal awal akun investasi API plus
          setoran. Ini perkiraan, bukan janji; hasil nyata bisa
          jauh berbeda.
        </p>
      </section>

      {/* Tangga dividen otomatis */}
      <section className="j3-card" aria-label="Tangga dividen">
        <div className="j3-card-head">
          <h3>Tangga dividen</h3>
          <span className="j3-badge">ESTIMATE</span>
        </div>
        <p className="j3-note">
          Modal investasi {idr(investmentCapital)} x {yieldLabel} ={' '}
          perkiraan dividen {idr(Math.round(estAnnual))}/tahun.
          Bukan janji. Dividen pertama hanya dihitung dari catatan
          RECEIVED{journey?.first_received
            ? `: ${journey.first_received.ticker} `
              + `${idr(journey.first_received.amount_idr)}`
              + ` pada ${fmtDate(journey.first_received.date)}`
            : ' (belum ada)'}.
        </p>
        {ladder.map((r) => (
          <div key={r.step} className="j3-comp">
            <div className="j3-row">
              <span>{idr(r.step)}/tahun</span>
              <b>{r.reached ? 'Tercapai (perkiraan)'
                : pct1(r.progress)}</b>
            </div>
            <Bar value={r.progress} />
            {!r.reached && (
              <small className="j3-sub">
                Kurang modal sekitar {idr(Math.round(r.shortfall))}{' '}
                (perlu sekitar {idr(Math.round(r.capitalNeeded))})
              </small>)}
          </div>
        ))}
      </section>

      {/* Insight maks 4 */}
      {insights.length > 0 && (
        <section className="j3-card" aria-label="Insight">
          <div className="j3-card-head"><h3>Insight</h3></div>
          {insights.map((i) => (
            <div key={i.t} className="j3-insight">
              <b>{i.t}</b>
              <p className="j3-note">{i.d}</p>
            </div>
          ))}
        </section>
      )}

      {/* EXPECTED berikutnya + tandai diterima */}
      <section className="j3-card" aria-label="Dividen terjadwal berikutnya">
        <div className="j3-card-head">
          <h3>Dividen berikutnya</h3>
          <span className="j3-badge warn">EXPECTED</span>
        </div>
        {dividend.next.length === 0
          ? <p className="j3-note">
              Belum ada jadwal dividen tercatat.</p>
          : dividend.next.map((n) => (
            <div key={n.id} className="j3-row j3-next">
              <span>
                <b>{n.ticker}</b>
                <small className="j3-sub">
                  Cum {fmtDate(n.cum_date)} · Bayar {fmtDate(n.pay_date)}
                </small>
              </span>
              <span className="j3-next-amt">
                <b>{idr(n.amount_idr)}</b>
                <button type="button" className="j3-btn ghost"
                  disabled={busy !== ''}
                  onClick={() => setPendingReceive(
                    { id: n.id, ticker: n.ticker, amount: n.amount_idr })}>
                  Tandai diterima</button>
              </span>
            </div>
          ))}
      </section>

      {/* Catat dividen: draft -> tinjau -> Confirm */}
      {!draft && (
        <button type="button" className="j3-btn j3-btn-full"
          onClick={() => { setDraft({ ...EMPTY }); setReview(false) }}>
          Catat dividen (draft, lalu Confirm)</button>
      )}
      {draft && !review && (
        <form className="j3-card j3-form"
          onSubmit={(e) => {
            e.preventDefault(); if (draftValid) setReview(true)
          }}>
          <h3>Draft dividen</h3>
          <label>Ticker
            <input value={draft.ticker} required maxLength={30}
              placeholder="mis. BBCA"
              onChange={(e) => setDraft(
                { ...draft, ticker: e.target.value })} />
          </label>
          <label>Nominal (Rp)
            <input value={draft.amount} required inputMode="numeric"
              placeholder="250000"
              onChange={(e) => setDraft(
                { ...draft, amount: e.target.value })} />
          </label>
          <label>Status
            <select value={draft.status}
              onChange={(e) => setDraft({
                ...draft,
                status: e.target.value as Draft['status'] })}>
              <option value="EXPECTED">EXPECTED (terjadwal)</option>
              <option value="RECEIVED">RECEIVED (sudah diterima)</option>
            </select>
          </label>
          {draft.status === 'EXPECTED' ? (<>
            <label>Tanggal cum
              <input type="date" value={draft.cumDate}
                onChange={(e) => setDraft(
                  { ...draft, cumDate: e.target.value })} />
            </label>
            <label>Tanggal bayar
              <input type="date" value={draft.payDate}
                onChange={(e) => setDraft(
                  { ...draft, payDate: e.target.value })} />
            </label>
          </>) : (
            <label>Tanggal diterima
              <input type="date" value={draft.receivedDate} required
                onChange={(e) => setDraft(
                  { ...draft, receivedDate: e.target.value })} />
            </label>
          )}
          <label>Catatan (opsional)
            <input value={draft.note} maxLength={500}
              onChange={(e) => setDraft(
                { ...draft, note: e.target.value })} />
          </label>
          <div className="j3-actions">
            <button type="button" className="j3-btn ghost"
              onClick={() => setDraft(null)}>Batalkan draft</button>
            <button type="submit" className="j3-btn"
              disabled={!draftValid}>Tinjau draft</button>
          </div>
        </form>
      )}
      {draft && review && (
        <section className="j3-card" aria-label="Konfirmasi catatan dividen">
          <h3>Confirm catatan dividen</h3>
          <p>
            {draft.ticker.trim().toUpperCase()} · {idrRaw(draftAmount)}
            {' · '}{draft.status}
            {draft.status === 'EXPECTED'
              ? ` · Cum ${fmtDate(draft.cumDate || null)}`
                + ` · Bayar ${fmtDate(draft.payDate || null)}`
              : ` · Diterima ${fmtDate(draft.receivedDate || null)}`}
          </p>
          <p className="j3-note">
            Hanya catatan; saldo akun tidak berubah.
          </p>
          <div className="j3-actions">
            <button type="button" className="j3-btn ghost"
              disabled={busy !== ''}
              onClick={() => setReview(false)}>Kembali</button>
            <button type="button" className="j3-btn"
              disabled={busy !== ''} onClick={saveDraft}>
              {busy === 'save' ? 'Menyimpan…' : 'Confirm simpan'}</button>
          </div>
        </section>
      )}

      {isTest && <StockbitImport initData={initData}
        onChanged={onChanged} />}

      <Sheet open={pendingReceive !== null}
        title={pendingReceive
          ? `Tandai dividen ${pendingReceive.ticker} `
            + `${idrRaw(pendingReceive.amount)} diterima hari ini?`
          : ''}
        description="Hanya catatan; saldo akun tidak berubah. Uang masuk akun tetap dicatat lewat intake."
        confirmLabel="Tandai diterima" cancelLabel="Batal"
        onCancel={() => setPendingReceive(null)}
        onConfirm={() => {
          const p = pendingReceive
          setPendingReceive(null)
          if (p) receive(p.id, p.ticker, p.amount)
        }} />
    </div>
  )
}

/** Impor PDF Stockbit (hanya TEST; server 404 di production):
 *  unggah -> draft -> Confirm eksplisit. Unggah tidak menulis
 *  apa pun; saldo akun tidak pernah bergerak. */
function StockbitImport({ initData, onChanged }: {
  initData: string; onChanged: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [draft, setDraft] = useState<StockbitDraft | null>(null)

  async function onFile(file: File | undefined) {
    if (!file || busy) return
    setBusy('draft')
    try {
      const d = await stockbitImportDraft(initData, file)
      setDraft(d)
      toast.success(d.rows.length
        ? `Draft siap: ${d.rows.length} baris terbaca. Belum ada yang ditulis; tinjau lalu Confirm.`
        : 'Tidak ada baris terbaca dari PDF itu. Tidak ada yang ditulis.')
    } catch (e) {
      toast.error(`Draft impor gagal: `
        + `${e instanceof Error ? e.message : 'error tidak diketahui'}. `
        + 'Tidak ada yang ditulis.')
    } finally { setBusy('') }
  }

  async function confirm() {
    if (!draft || busy) return
    setBusy('confirm')
    try {
      const r = await stockbitImportConfirm(initData, draft.rows)
      toast.success(
        `Impor terkonfirmasi. Kepemilikan diperbarui: `
        + `${r.updated_tickers.join(', ') || 'tidak ada'}`
        + (r.skipped.length
          ? `. Dilewati: ${r.skipped.map((x) => x.ticker).join(', ')}`
          : '')
        + '. Saldo akun tidak berubah.')
      setDraft(null)
      onChanged()
    } catch (e) {
      toast.error(`Confirm impor gagal: `
        + `${e instanceof Error ? e.message : 'error tidak diketahui'}. `
        + 'Tidak ada yang ditulis.')
    } finally { setBusy('') }
  }

  return (
    <section className="j3-card" aria-label="Impor PDF Stockbit (TEST)">
      <div className="j3-card-head">
        <h3>Impor PDF Stockbit</h3>
        <span className="j3-badge warn">TEST</span>
      </div>
      <p className="j3-note">
        Unggah PDF riwayat transaksi untuk pratinjau draft.
        Mengunggah tidak menulis apa pun; hanya tombol Confirm
        yang memperbarui snapshot kepemilikan.
      </p>
      <label className="j3-file">PDF riwayat transaksi
        <input type="file" accept="application/pdf,.pdf"
          disabled={busy !== ''}
          onChange={(e) => onFile(e.target.files?.[0])} />
      </label>
      {busy === 'draft' && <p className="j3-note">Membaca PDF…</p>}
      {draft && (<>
        {draft.already_imported && (
          <p className="j3-note j3-warn">
            File yang sama sudah pernah diimpor (dedupe);
            Confirm lagi akan ditolak.</p>)}
        {draft.warnings.map((w) => (
          <p className="j3-note" key={w}>Peringatan: {w}</p>))}
        {draft.positions.length > 0 && (
          <div className="j3-rows">
            {draft.positions.map((pos) => (
              <div className="j3-row" key={pos.ticker}>
                <span><b>{pos.ticker}</b>
                  <small className="j3-sub">
                    {pos.quantity_shares.toLocaleString('id-ID')} lembar
                    {' · '}rata-rata {pos.avg_cost === null
                      ? 'belum ada data'
                      : idrRaw(Math.round(pos.avg_cost))}
                  </small></span>
                <span>{pos.blocked ? 'Terblokir, riwayat sebagian'
                  : pos.closed ? 'Tertutup, tidak diubah'
                  : 'Diperbarui saat Confirm'}</span>
              </div>
            ))}
          </div>)}
        <p className="j3-note">
          {draft.rows.length} baris terbaca. Harga pasar tidak ada
          di file; tetap belum ada data sampai harga snapshot
          terverifikasi dicatat.
        </p>
        <div className="j3-actions">
          <button type="button" className="j3-btn ghost"
            disabled={busy !== ''}
            onClick={() => setDraft(null)}>Batalkan draft</button>
          <button type="button" className="j3-btn"
            disabled={busy !== '' || draft.rows.length === 0
              || draft.already_imported}
            onClick={confirm}>
            {busy === 'confirm' ? 'Mengonfirmasi…' : 'Confirm impor'}
          </button>
        </div>
      </>)}
    </section>
  )
}
