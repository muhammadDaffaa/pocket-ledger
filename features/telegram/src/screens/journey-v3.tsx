// Journey v3 (Phase 5 part B, 30 Dec 2026): dividend screen v3,
// English, v3 tokens, no emoji. Replaces the old DividendCard in
// App; the old file is kept for its tests. RECEIVED / EXPECTED /
// ESTIMATE always stay separate and labelled; prices/schedules
// without verified data show "no data yet", never a guessed
// figure. Recording a dividend stays draft -> review -> Confirm
// (never auto-write).
import { useMemo, useState } from 'react'
import {
  createDividend, markDividendReceived, setDividendTarget,
  stockbitImportConfirm, stockbitImportDraft,
  type DividendSummary, type StockbitDraft,
} from '../api'
import { idr, idrRaw, isMasked } from '../privacy'
import { useToast } from '../toast'
import { Sheet } from '../components'
import { Icon } from '../components/icons'
import { Donut, HeroLeaf } from '../category-visual'
import './journey-v3.css'

type Account = {
  name: string; subtype?: string; balance_as_of: number
  currency?: string; active?: boolean
}
export type JourneyV3Props = {
  initData: string; dividend: DividendSummary; isTest: boolean
  investmentCapital?: number; accounts?: Account[]
  // Real API position (summary.position); absent in unit fixtures
  // that do not exercise the hero — never faked as Rp0.
  position?: { tracked_assets: number
    tracked_liabilities: number; tracked_net_worth: number }
  onChanged: () => void
}

const fmtDate = (iso: string | null) => {
  if (!iso) return 'no data yet'
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB',
        { day: 'numeric', month: 'short', year: 'numeric' })
}
const pct1 = (n: number) =>
  `${n.toLocaleString('en-GB', { maximumFractionDigits: 1 })}%`
const moneyNative = (n: number | null, currency: string) => {
  if (n === null) return 'no data yet'
  if (isMasked()) return currency === 'USD' ? '$••••' : 'Rp••••••'
  return currency === 'USD'
    ? `${n < 0 ? '-' : ''}$${Math.abs(n).toLocaleString('en-US',
        { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : idrRaw(Math.round(n))
}

/** Dividend ladder (Phase 1 logic, same as computeLadder in
 *  DividendCard): investment capital x yield, steps
 *  100K/1M/10M/target. An estimate, not a promise. */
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

/** Daily passive-income levels (estimate from capital x yield). */
export const PASSIVE_LEVELS = [
  { name: 'Candy', perDay: 2_000 },
  { name: 'Parking', perDay: 5_000 },
  { name: 'Coffee', perDay: 15_000 },
  { name: 'Lunch', perDay: 50_000 },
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
  { id: 'moderate', name: 'Moderate', growthPct: 8, yieldPct: 5 },
  { id: 'bullish', name: 'Bullish', growthPct: 14, yieldPct: 6 },
] as const
export type ScenarioId = typeof SCENARIOS[number]['id']

/** Monthly-compound forecast: starting investment capital +
 *  monthly deposit, scenario annual return. An estimate. */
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

/** Months until estimated annual dividends reach the target
 *  (Moderate scenario + given deposit); null when > 50 years
 *  or there is no target. */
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
const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

type Draft = {
  ticker: string; amount: string; status: 'EXPECTED' | 'RECEIVED'
  cumDate: string; payDate: string; receivedDate: string; note: string
}
const EMPTY: Draft = {
  ticker: '', amount: '', status: 'EXPECTED',
  cumDate: '', payDate: '', receivedDate: '', note: '',
}

const INVESTMENT_SUBTYPES = new Set([
  'INVESTMENT', 'BROKERAGE', 'STOCK', 'STOCKS', 'MUTUAL_FUND',
  'RDPU', 'ETF', 'BOND', 'DEPOSIT', 'TIME_DEPOSIT',
  'FIXED_DEPOSIT', 'SAVINGS_FUND',
])

/** Investment capital (IDR) for estimates. App's prop filter
 *  (subtype === 'investment') never matches the uppercase API
 *  enums / Saving accounts, so it arrives as Rp0. Derive here:
 *  dividend.savings.items in IDR excluding RDN settlement cash
 *  (name RDN / label settlement), including IDX + RDPU (a
 *  negative balance reduces the total); fall back to the
 *  accounts prop (investment subtypes, IDR, active, excluding
 *  RDN by name); use the derived figure when > 0, else the
 *  prop. RECEIVED/EXPECTED/ESTIMATE stay separate regardless. */
export function deriveInvestmentCapital(
  dividend: DividendSummary, accounts: Account[] = [],
  propCapital = 0,
): number {
  const fromSavings = (dividend.savings?.items ?? [])
    .filter((i) => i.currency === 'IDR'
      && !/\brdn\b/i.test(i.name)
      && !/settlement/i.test(i.label))
    .reduce((sum, i) => sum + i.balance, 0)
  if (fromSavings > 0) return fromSavings
  const fromAccounts = accounts
    .filter((a) => a.active !== false
      && (a.currency ?? 'IDR') === 'IDR'
      && INVESTMENT_SUBTYPES.has((a.subtype ?? '').toUpperCase())
      && !/\brdn\b/i.test(a.name))
    .reduce((sum, a) => sum + a.balance_as_of, 0)
  if (fromAccounts > 0) return fromAccounts
  return propCapital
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
  investmentCapital: propCapital = 0, accounts = [], position,
  onChanged }: JourneyV3Props) {
  const investmentCapital = deriveInvestmentCapital(
    dividend, accounts, propCapital)
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [review, setReview] = useState(false)
  const [targetInput, setTargetInput] = useState<string | null>(null)
  const [pendingReceive, setPendingReceive] = useState<
    { id: number; ticker: string; amount: number } | null>(null)
  const [period, setPeriod] = useState<'day' | 'month' | 'year'>('day')
  const [selMonth, setSelMonth] = useState<string | null>(null)
  const [scenario, setScenario] = useState<ScenarioId>('moderate')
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
    ? `verified yield on cost ${pct1(yieldPct)}`
    : 'assumed 5% yield'
  const estAnnual = investmentCapital * yieldPct / 100
  const passive = passiveLevel(estAnnual, investmentCapital, yieldPct)
  const ladder = computeLadderV3(investmentCapital, yieldPct,
    dividend.target_idr)
  const nextStep = ladder.find((r) => !r.reached)

  // 1) Annual target.
  const target = dividend.target_idr
  const received = dividend.received_ytd_idr
  const targetPct = target && target > 0 ? received / target * 100 : null
  const estYearTotal = received + dividend.expected_total_idr

  // 3) 12-month RECEIVED bars, colour per top-5 stock + Other.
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
  const colorOf = (name: string) => name === 'Other'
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
          ? s.ticker : 'Other'
        segMap.set(name, (segMap.get(name) ?? 0) + s.amount_idr)
      }
      if (m && !m.segments?.length && m.amount_idr > 0) {
        segMap.set('Other', m.amount_idr)
      }
      return {
        key, label: MONTH_SHORT[d.getMonth()],
        year: d.getFullYear(), total: m?.amount_idr ?? 0,
        segments: [...segMap].map(([name, amount]) => ({ name, amount }))
          .sort((a, b) => b.amount - a.amount),
      }
    })
    // topTickers derives from tickerTotals; journey is the basis.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [journey, tickerTotals])
  const maxMonth = Math.max(1, ...months12.map((m) => m.total))
  const selectedMonth = months12.find((m) => m.key === selMonth)

  // 4) Dividend source health.
  const totalReceivedAll = journey?.total_received_idr
    ?? tickerTotals.reduce((a, t) => a + t.total, 0)
  const largest = tickerTotals[0] ?? null
  const largestShare = largest && totalReceivedAll > 0
    ? largest.total / totalReceivedAll * 100 : null
  const sourceCount = tickerTotals.filter((t) => t.total > 0).length

  // 5) Composition: stocks / RDPU / RDN cash (IDR), US separate.
  const savingsItems = dividend.savings?.items ?? []
  const classify = (name: string, label: string, currency: string) => {
    const s = `${name} ${label}`.toLowerCase()
    if (currency !== 'IDR') return 'us'
    if (/rdpu|reksa|money market/.test(s)) return 'rdpu'
    if (/rdn|kas|cash|settlement/.test(s)) return 'cash'
    return 'stocks'
  }
  const comp = { stocks: 0, rdpu: 0, cash: 0, us: 0 }
  if (savingsItems.length) {
    for (const s of savingsItems) {
      comp[classify(s.name, s.label, s.currency)] += s.balance
    }
  } else {
    for (const a of accounts) {
      if (!INVESTMENT_SUBTYPES.has((a.subtype ?? '').toUpperCase())
        && !/rdn|rdpu/i.test(a.name)) continue
      comp[classify(a.name, '', a.currency ?? 'IDR')] += a.balance_as_of
    }
  }
  const compIdrTotal = comp.stocks + comp.rdpu + comp.cash
  const compRows = [
    { name: 'Stocks (recorded capital)', value: comp.stocks },
    { name: 'RDPU (money market fund)', value: comp.rdpu },
    { name: 'RDN cash', value: comp.cash },
  ]
  // Reference donut: Stocks / Mutual Funds / Others (% of the
  // positive recorded IDR balances; a negative RDPU balance is
  // shown as 0% here and stays exact in Portfolio composition).
  const allocRows = [
    { name: 'Stocks', value: Math.max(0, comp.stocks),
      color: '#183B32' },
    { name: 'Mutual Funds', value: Math.max(0, comp.rdpu),
      color: '#7FB69E' },
    { name: 'Others', value: Math.max(0, comp.cash),
      color: '#D9A05B' },
  ]
  const allocTotal = allocRows.reduce((a, r) => a + r.value, 0)

  // Portfolio condition + forecast.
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
  const fcBaseModerate = forecast(investmentCapital, deposit, horizon, 8, 5)
  const fcBullish = forecast(investmentCapital, deposit, horizon, 14, 6)
  const monthsTarget = monthsToTarget(investmentCapital, deposit, target)

  // Insights, max 4.
  const rdn = accounts.find((a) => /rdn/i.test(a.name)
    && a.balance_as_of > 0)
  const negative = accounts.filter((a) => a.balance_as_of < 0)
  const missingDiv = idrGroups.reduce(
    (a, g) => a + (g.missing_dividend_count ?? 0), 0)
  const overdue = dividend.next_dividend?.overdue ? 1 : 0
  const insights = [
    ...(negative.length ? [{ t: 'Negative balance',
      d: `${negative.map((a) => a.name).join(', ')} needs correcting` }] : []),
    ...(missingDiv + overdue > 0 ? [{ t: 'Dividends not yet recorded',
      d: `${missingDiv + overdue} record(s) to check` }] : []),
    ...(rdn ? [{ t: 'Idle RDN cash',
      d: `${idr(rdn.balance_as_of)} not yet invested` }] : []),
    ...(largestShare !== null && largestShare > 25
      ? [{ t: 'Concentrated dividend source',
          d: `${largest?.ticker} provides ${pct1(largestShare)} of dividends received` }] : []),
    ...(nextStep ? [{ t: 'Next ladder step',
      d: `${idr(nextStep.step)}/year, about ${idr(nextStep.shortfall)} more capital needed (estimate)` }] : []),
  ].slice(0, 4)

  async function receive(id: number, ticker: string, amount: number) {
    if (busy) return
    setBusy(`recv-${id}`)
    try {
      const r = await markDividendReceived(initData, id)
      toast.success(r.already_received
        ? `Dividend ${ticker} was already recorded as received; not duplicated.`
        : `Dividend ${ticker} ${idrRaw(amount)} recorded as received.`)
      onChanged()
    } catch (e) {
      toast.error(`Failed to mark dividend ${ticker} as received: `
        + `${e instanceof Error ? e.message : 'unknown error'}. `
        + 'Nothing changed.')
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
      toast.success(`Dividend ${draft.ticker.trim().toUpperCase()} `
        + `${idrRaw(draftAmount)} recorded (${draft.status}).`)
      setDraft(null); setReview(false)
      onChanged()
    } catch (e) {
      toast.error(`Failed to save dividend: `
        + `${e instanceof Error ? e.message : 'unknown error'}. `
        + 'Your draft is still here.')
    } finally { setBusy('') }
  }

  async function saveTarget() {
    if (targetInput === null || busy) return
    const value = Number(targetInput.replace(/[^\d]/g, ''))
    if (!value) { toast.error('Target must be more than 0.'); return }
    setBusy('target')
    try {
      await setDividendTarget(initData, value)
      toast.success(`Dividend target ${idrRaw(value)} saved.`)
      setTargetInput(null)
      onChanged()
    } catch (e) {
      toast.error(`Failed to save target: `
        + `${e instanceof Error ? e.message : 'unknown error'}.`)
    } finally { setBusy('') }
  }

  const passiveValue = period === 'day' ? passive.perDay
    : period === 'month' ? passive.perMonth : passive.perYear

  return (
    <div className="j3">
      <header className="j3-head">
        <h2 className="v3-head-ic"><Icon name="sprout" size={18} /> Perjalanan</h2>
        {isTest && <span className="j3-badge warn">TEST DUMMY</span>}
      </header>
      <p className="j3-note">
        Received (RECEIVED) is different from scheduled (EXPECTED)
        and estimated (ESTIMATE). The three are never added
        together without a label.
      </p>

      {/* Reference composition (30 Dec 2026): Net Worth hero,
          Investment Journey dividends card with 12-month bars,
          Portfolio Allocation donut. Real API data only; every
          detail collapse below keeps its full logic. */}
      {position && (
        <section className="j3-card j3-hero" aria-label="Net worth">
          <small className="j3-sub">Net Worth</small>
          <strong className="j3-big">
            {idr(position.tracked_net_worth)}</strong>
          <div className="qw-hero-split">
            <div><small>Assets</small>
              <b>{idr(position.tracked_assets)}</b></div>
            <div><small>Liabilities</small>
              <b>{idr(position.tracked_liabilities)}</b></div>
          </div>
          <HeroLeaf />
        </section>)}

      <section className="j3-card" aria-label="Investment journey">
        <div className="j3-card-head">
          <h3>Investment Journey</h3>
          <span className="j3-badge">RECEIVED</span>
        </div>
        <small className="j3-sub">Dividends Received · {dividend.year}</small>
        <strong className="j3-big">{idr(received)}</strong>
        <div className="j3-split">
          <div><small>Expected (EXPECTED)</small>
            <b>{idr(dividend.expected_total_idr)}</b></div>
          <div><small>Received (RECEIVED)</small>
            <b>{idr(received)}</b></div>
        </div>
        <div className="j3-monthbars" role="img"
          aria-label={'Dividends received per month, last 12 months: '
            + months12.map((m) =>
              `${m.label} ${m.year} ${idr(m.total)}`).join(', ')}>
          {months12.map((m, i) => (
            <div className="j3-monthcol" key={m.key}>
              <span className="j3-monthtrack">
                <span className={'j3-monthbar'
                  + (i === months12.length - 1 ? ' last' : '')
                  + (m.total > 0 ? '' : ' empty')}
                  style={{ height: m.total > 0
                    ? `${Math.max(6, m.total / maxMonth * 100)}%`
                    : '4px' }} />
              </span>
              <small>{m.label}</small>
            </div>))}
        </div>
        <p className="j3-note">
          Monthly bars are RECEIVED only, last 12 months.
          Expected is scheduled, not received yet.
        </p>
      </section>

      {allocTotal > 0 && (
        <section className="j3-card" aria-label="Portfolio allocation">
          <h3>Portfolio Allocation</h3>
          <Donut ariaLabel="Portfolio allocation by recorded IDR"
            centerTop={allocTotal >= 1_000_000
              ? `Rp${(allocTotal / 1_000_000).toLocaleString('en-GB', { maximumFractionDigits: 1 })}M`
              : idr(Math.round(allocTotal))}
            centerBottom="recorded IDR"
            items={allocRows} />
          <p className="j3-note">
            Recorded IDR balances. Mutual Funds is RDPU; Others is
            RDN settlement cash. US holdings stay separate.
          </p>
        </section>)}

      {/* 1) Annual target */}
      <details className="j3-card" aria-label="Annual dividend target"><summary className="j3-summary">Annual dividend target<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head">
          <span className="j3-badge">RECEIVED</span>
        </div>
        <p className="j3-sub">Received so far this year</p>
        <strong className="j3-big">{idr(received)}</strong>
        {target ? (<>
          <Bar value={targetPct ?? 0} />
          <div className="j3-rows">
            <div className="j3-row"><span>Annual target</span>
              <b>{idr(target)}</b></div>
            <div className="j3-row"><span>Reached</span>
              <b>{pct1(targetPct ?? 0)}</b></div>
            <div className="j3-row"><span>Remaining to target</span>
              <b>{idr(Math.max(0, target - received))}</b></div>
          </div>
        </>) : (
          <p className="j3-note">No annual target set yet.</p>
        )}
        <div className="j3-rows">
          <div className="j3-row">
            <span>Scheduled, not yet received (EXPECTED)</span>
            <b>{idr(dividend.expected_total_idr)}</b></div>
          <div className="j3-row">
            <span>Estimated total this year (ESTIMATE)</span>
            <b>{idr(estYearTotal)}</b></div>
        </div>
        <p className="j3-note">
          Estimated total = received + scheduled, only if every
          scheduled dividend is actually paid. Not a promise.
        </p>
        {targetInput === null ? (
          <button type="button" className="j3-btn ghost"
            onClick={() => setTargetInput(target ? String(target) : '')}>
            {target ? 'Change target' : 'Set target'}</button>
        ) : (
          <div className="j3-inline-form">
            <input value={targetInput} inputMode="numeric"
              aria-label="Dividend target (Rp)" placeholder="5000000"
              onChange={(e) => setTargetInput(e.target.value)} />
            <button type="button" className="j3-btn ghost"
              onClick={() => setTargetInput(null)}>Cancel</button>
            <button type="button" className="j3-btn" disabled={busy !== ''}
              onClick={saveTarget}>Save target</button>
          </div>
        )}
      </details>

      {/* 2) Passive income */}
      <details className="j3-card" aria-label="Estimated passive income"><summary className="j3-summary">Estimated passive income<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head">
          <span className="j3-badge">ESTIMATE</span>
        </div>
        <Seg label="Passive income period" value={period}
          onChange={setPeriod}
          options={[
            { id: 'day', label: 'Day' },
            { id: 'month', label: 'Month' },
            { id: 'year', label: 'Year' },
          ]} />
        <strong className="j3-big">{idr(Math.round(passiveValue))}</strong>
        <p className="j3-sub">
          per {period} · about {idr(Math.round(passive.perHour))} per hour
        </p>
        <p className="j3-note">
          Estimate from investment capital {idr(investmentCapital)} x{' '}
          {yieldLabel} = {idr(Math.round(estAnnual))}/year.
          Actually received this year: {idr(received)} (RECEIVED).
        </p>
        <ul className="j3-levels">
          {PASSIVE_LEVELS.map((l) => {
            const hit = passive.perDay >= l.perDay
            const isNext = passive.next?.name === l.name
            return (
              <li key={l.name} className={hit ? 'hit' : isNext ? 'next' : ''}>
                <span>{l.name}</span>
                <small>{idr(l.perDay)}/day</small>
                <b>{hit ? 'Reached (estimate)'
                  : isNext
                    ? `about ${idr(Math.round(passive.shortfallCapital))} more capital needed`
                    : 'Not yet'}</b>
              </li>
            )
          })}
        </ul>
        {passive.reached && !passive.next && (
          <p className="j3-note">All levels reached on this estimate.</p>)}
      </details>

      {/* 3) 12-month dividend bars */}
      <details className="j3-card" aria-label="Dividends received, 12 months"><summary className="j3-summary">Dividends received, 12 months<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head">
          <span className="j3-badge">RECEIVED</span>
        </div>
        <div className="j3-bars" role="group"
          aria-label="Monthly dividend bars; tap a month for detail">
          {months12.map((m) => (
            <button key={m.key} type="button" className="j3-barcol"
              aria-pressed={selMonth === m.key}
              aria-label={`${m.label} ${m.year}: received ${idr(m.total)}`}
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
              ...(tickerTotals.length > 5 ? ['Other'] : [])]
              .map((name) => {
                const total = name === 'Other'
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
            <b>{selectedMonth.label} {selectedMonth.year}</b> received{' '}
            <b>{idr(selectedMonth.total)}</b>
            {selectedMonth.segments.map((s) => (
              <span key={s.name}> · {s.name} {idr(s.amount)}</span>
            ))}
            {selectedMonth.total === 0 && ' · empty month'}
          </p>
        ) : (
          <p className="j3-note">
            Colour per stock (top 5 + Other). Empty months show
            as a dot. Tap a month for detail.
            Total recorded as received: {idr(totalReceivedAll)}.
          </p>
        )}
      </details>

      {/* 4) Dividend source health */}
      <details className="j3-card" aria-label="Dividend source health"><summary className="j3-summary">Dividend source health<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head"></div>
        {largest && largestShare !== null ? (<>
          <div className="j3-rows">
            <div className="j3-row">
              <span>Largest source: {largest.ticker}</span>
              <b className={largestShare > 25 ? 'j3-warn' : ''}>
                {pct1(largestShare)}</b></div>
          </div>
          <Bar value={largestShare} warn={largestShare > 25} />
          {largestShare > 25 && (
            <p className="j3-note j3-warn">
              Warning: one source is over 25% of dividends received.
            </p>)}
          <div className="j3-rows">
            <div className="j3-row"><span>Dividend sources</span>
              <b>{sourceCount} stock{sourceCount === 1 ? '' : 's'}</b></div>
            <div className="j3-row">
              <span>Diversification</span>
              <b>{sourceCount >= 5 ? 'Well spread'
                : sourceCount >= 3 ? 'Getting spread' : 'Still narrow'}</b>
            </div>
          </div>
          <p className="j3-note">
            Simulation: if the {largest.ticker} dividend fell 50%,
            total received would drop by about{' '}
            {idr(Math.round(largest.total / 2))} to{' '}
            {idr(Math.round(totalReceivedAll - largest.total / 2))}{' '}
            ({pct1(largestShare / 2)} lower). A simulation,
            not a prediction.
          </p>
        </>) : (
          <p className="j3-note">
            No dividends recorded as received yet, so source
            health cannot be assessed.
          </p>
        )}
      </details>

      {/* 5) Portfolio composition */}
      <details className="j3-card" aria-label="Portfolio composition"><summary className="j3-summary">Portfolio composition<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head"></div>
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
            <div className="j3-row"><span>Total recorded IDR</span>
              <b>{idr(Math.round(compIdrTotal))}</b></div>
            <div className="j3-row"><span>US (separate)</span>
              <b>{comp.us !== 0
                ? moneyNative(comp.us, 'USD') : 'no data yet'}</b></div>
          </div>
          <p className="j3-note">
            Shares are calculated from total recorded IDR. US
            values are not converted to IDR without a verified
            exchange rate.
          </p>
        </>) : (
          <p className="j3-note">No composition data yet.</p>
        )}
      </details>

      {/* 6) Per-stock detail */}
      <details className="j3-card" aria-label="Per-stock detail"><summary className="j3-summary">Per-stock detail<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head"></div>
        {dividend.holdings.groups.every((g) => !g.items.length) && (
          <p className="j3-note">No stock holdings data yet.</p>)}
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
                      ? 'share: no data yet'
                      : `share ${pct1(h.allocation_percent)}`}</span>
                  </div>
                  <div className="j3-grid">
                    <div><small>Capital</small>
                      <b>{moneyNative(h.cost_basis, h.currency)}</b></div>
                    <div><small>Yield on cost</small>
                      <b>{h.dividend_yield_on_cost_percent === null
                        ? 'no data yet'
                        : pct1(h.dividend_yield_on_cost_percent)}</b></div>
                    <div><small>Dividend yield</small>
                      <b>{divYield === null
                        ? 'no data yet' : pct1(divYield)}</b></div>
                    <div><small>Dividends received</small>
                      <b>{h.dividend_received === null
                        ? 'no data yet'
                        : moneyNative(h.dividend_received,
                            h.currency)}</b></div>
                    <div><small>Floating P/L</small>
                      <b className={h.growth === null ? ''
                        : h.growth > 0 ? 'j3-pos'
                        : h.growth < 0 ? 'j3-neg' : ''}>
                        {h.growth === null ? 'no data yet'
                          : `${moneyNative(h.growth, h.currency)}`
                            + (h.growth_percent === null ? ''
                              : ` (${pct1(h.growth_percent)})`)}</b></div>
                    <div><small>Total return</small>
                      <b>{h.total_return === null ? 'no data yet'
                        : `${moneyNative(h.total_return, h.currency)}`
                          + (h.total_return_percent === null ? ''
                            : ` (${pct1(h.total_return_percent)})`)}</b></div>
                  </div>
                  <p className="j3-note">
                    {h.last_price === null
                      ? 'No verified market price data yet.'
                      : `Price ${moneyNative(h.last_price, h.currency)}`
                        + ` as of ${fmtDate(h.price_date)}`
                        + (h.source_note
                          ? ` · source: ${h.source_note}` : '')}
                    {' · '}
                    {schedule
                      ? `EXPECTED schedule: cum ${fmtDate(schedule.cum_date)}`
                        + `, pay ${fmtDate(schedule.pay_date)}`
                      : 'No next dividend schedule data yet.'}
                  </p>
                </article>
              )
            })}
          </div>
        ))}
        {usdGroups.length > 0 && (
          <p className="j3-note">
            US stocks are shown in USD, separate from IDR.
          </p>)}
      </details>

      {/* Portfolio condition (above the forecast) */}
      <details className="j3-card" aria-label="Portfolio condition"><summary className="j3-summary">Portfolio condition<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head"></div>
        <div className="j3-rows">
          <div className="j3-row"><span>Investment capital</span>
            <b>{idr(investmentCapital)}</b></div>
          <div className="j3-row"><span>IDR stocks market value</span>
            <b>{hasMarket
              ? `${idr(Math.round(marketValue))}`
                + (missingPrices > 0
                  ? ` (partial, ${missingPrices} price(s) missing)`
                  : '')
              : 'no data yet'}</b></div>
          <div className="j3-row"><span>Largest position share</span>
            <b>{maxAlloc > 0 ? pct1(maxAlloc) : 'no data yet'}</b></div>
          {hasMarket && (
            <div className="j3-row">
              <span>Simulation: market down 20%</span>
              <b>{idr(Math.round(marketValue * 0.8))}
                <small> · down {idr(Math.round(marketValue * 0.2))}</small>
              </b></div>
          )}
        </div>
        <p className="j3-note">
          Bigger deposit vs a good market ({horizon} years,
          estimate): adding Rp500,000/mo on the Moderate scenario
          produces about{' '}
          {idr(Math.round(fcExtraDeposit.value - fcBaseModerate.value))}{' '}
          more; a Bullish market with the same deposit produces
          about{' '}
          {idr(Math.round(fcBullish.value - fcBaseModerate.value))}{' '}
          more than Moderate. The deposit is in your control,
          the market is not.
        </p>
        <p className="j3-note">
          {target
            ? monthsTarget === null
              ? 'The annual dividend target is not reached within 50 years on the Moderate scenario with the selected deposit (estimate).'
              : monthsTarget === 0
                ? 'Estimated annual dividends already reach the target on the Moderate scenario.'
                : `Time to reach the annual dividend target: about ${monthsTarget} months on the Moderate scenario with a ${idr(deposit)}/mo deposit (estimate).`
            : 'Time to target cannot be calculated because no target is set.'}
        </p>
      </details>

      {/* 3-scenario forecast */}
      <details className="j3-card" aria-label="Growth forecast"><summary className="j3-summary">Growth forecast<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head">
          <span className="j3-badge">ESTIMATE</span>
        </div>
        <Seg label="Scenario" value={scenario} onChange={setScenario}
          options={SCENARIOS.map((s) => ({
            id: s.id,
            label: `${s.name} ${s.growthPct > 0 ? '+' : ''}${s.growthPct}%`,
          }))} />
        <Seg label="Horizon" value={horizon} onChange={setHorizon}
          options={[1, 3, 5, 10].map((y) => ({
            id: y, label: `${y} year${y === 1 ? '' : 's'}`,
          }))} />
        <Seg label="Monthly deposit" value={deposit}
          onChange={setDeposit}
          options={[500_000, 1_000_000, 2_000_000].map((d) => ({
            id: d, label: d >= 1_000_000 ? `Rp${d/1_000_000}M/mo` : `Rp${d/1_000}k/mo`,
          }))} />
        <strong className="j3-big">{idr(Math.round(fc.value))}</strong>
        <p className="j3-sub">
          estimated value after {horizon} year{horizon === 1 ? '' : 's'} ·{' '}
          {scen.name} scenario (growth {scen.growthPct}%/year, yield{' '}
          {scen.yieldPct}%)
        </p>
        <div className="j3-rows">
          <div className="j3-row"><span>Starting capital (investment)</span>
            <b>{idr(investmentCapital)}</b></div>
          <div className="j3-row"><span>Total deposited</span>
            <b>{idr(Math.round(fc.deposited))}</b></div>
          <div className="j3-row"><span>Estimated gain</span>
            <b className={fc.gain < 0 ? 'j3-neg' : 'j3-pos'}>
              {idr(Math.round(fc.gain))}</b></div>
          <div className="j3-row">
            <span>Estimated annual dividends at horizon end</span>
            <b>{idr(Math.round(fc.dividendYear))}</b></div>
        </div>
        <p className="j3-note">
          Monthly compounding from starting investment capital
          plus deposits. This is an estimate, not a promise;
          actual results can differ a lot.
        </p>
      </details>

      {/* Automatic dividend ladder */}
      <details className="j3-card" aria-label="Dividend ladder"><summary className="j3-summary">Dividend ladder<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head">
          <span className="j3-badge">ESTIMATE</span>
        </div>
        <p className="j3-note">
          Investment capital {idr(investmentCapital)} x {yieldLabel} ={' '}
          estimated dividends {idr(Math.round(estAnnual))}/year.
          Not a promise. The first dividend is counted only from
          RECEIVED records{journey?.first_received
            ? `: ${journey.first_received.ticker} `
              + `${idr(journey.first_received.amount_idr)}`
              + ` on ${fmtDate(journey.first_received.date)}`
            : ' (none yet)'}.
        </p>
        {ladder.map((r) => (
          <div key={r.step} className="j3-comp">
            <div className="j3-row">
              <span>{idr(r.step)}/year</span>
              <b>{r.reached ? 'Reached (estimate)'
                : pct1(r.progress)}</b>
            </div>
            <Bar value={r.progress} />
            {!r.reached && (
              <small className="j3-sub">
                About {idr(Math.round(r.shortfall))} more capital
                needed (about {idr(Math.round(r.capitalNeeded))} total)
              </small>)}
          </div>
        ))}
      </details>

      {/* Insights, max 4 */}
      {insights.length > 0 && (
        <details className="j3-card" aria-label="Insight"><summary className="j3-summary">Insight<span className="j3-chev" aria-hidden="true">›</span></summary>
          <div className="j3-card-head"></div>
          {insights.map((i) => (
            <div key={i.t} className="j3-insight">
              <b>{i.t}</b>
              <p className="j3-note">{i.d}</p>
            </div>
          ))}
        </details>
      )}

      {/* Next EXPECTED + mark received */}
      <details className="j3-card" aria-label="Next scheduled dividends"><summary className="j3-summary">Next scheduled dividends<span className="j3-chev" aria-hidden="true">›</span></summary>
        <div className="j3-card-head">
          <span className="j3-badge warn">EXPECTED</span>
        </div>
        {dividend.next.length === 0
          ? <p className="j3-note">
              No dividend schedule recorded yet.</p>
          : dividend.next.map((n) => (
            <div key={n.id} className="j3-row j3-next">
              <span>
                <b>{n.ticker}</b>
                <small className="j3-sub">
                  Cum {fmtDate(n.cum_date)} · Pay {fmtDate(n.pay_date)}
                </small>
              </span>
              <span className="j3-next-amt">
                <b>{idr(n.amount_idr)}</b>
                <button type="button" className="j3-btn ghost"
                  disabled={busy !== ''}
                  onClick={() => setPendingReceive(
                    { id: n.id, ticker: n.ticker, amount: n.amount_idr })}>
                  Mark received</button>
              </span>
            </div>
          ))}
      </details>

      {/* Record dividend: draft -> review -> Confirm */}
      {!draft && (
        <button type="button" className="j3-btn j3-btn-full"
          onClick={() => { setDraft({ ...EMPTY }); setReview(false) }}>
          Record dividend (draft, then Confirm)</button>
      )}
      {draft && !review && (
        <form className="j3-card j3-form"
          onSubmit={(e) => {
            e.preventDefault(); if (draftValid) setReview(true)
          }}>
          
          <label>Ticker
            <input value={draft.ticker} required maxLength={30}
              placeholder="e.g. BBCA"
              onChange={(e) => setDraft(
                { ...draft, ticker: e.target.value })} />
          </label>
          <label>Amount (Rp)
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
              <option value="EXPECTED">EXPECTED (scheduled)</option>
              <option value="RECEIVED">RECEIVED (already received)</option>
            </select>
          </label>
          {draft.status === 'EXPECTED' ? (<>
            <label>Cum date
              <input type="date" value={draft.cumDate}
                onChange={(e) => setDraft(
                  { ...draft, cumDate: e.target.value })} />
            </label>
            <label>Pay date
              <input type="date" value={draft.payDate}
                onChange={(e) => setDraft(
                  { ...draft, payDate: e.target.value })} />
            </label>
          </>) : (
            <label>Date received
              <input type="date" value={draft.receivedDate} required
                onChange={(e) => setDraft(
                  { ...draft, receivedDate: e.target.value })} />
            </label>
          )}
          <label>Note (optional)
            <input value={draft.note} maxLength={500}
              onChange={(e) => setDraft(
                { ...draft, note: e.target.value })} />
          </label>
          <div className="j3-actions">
            <button type="button" className="j3-btn ghost"
              onClick={() => setDraft(null)}>Discard draft</button>
            <button type="submit" className="j3-btn"
              disabled={!draftValid}>Review draft</button>
          </div>
        </form>
      )}
      {draft && review && (
        <details className="j3-card" aria-label="Confirm dividend record" open><summary className="j3-summary">Confirm dividend record<span className="j3-chev" aria-hidden="true">›</span></summary>
          
          <p>
            {draft.ticker.trim().toUpperCase()} · {idrRaw(draftAmount)}
            {' · '}{draft.status}
            {draft.status === 'EXPECTED'
              ? ` · Cum ${fmtDate(draft.cumDate || null)}`
                + ` · Pay ${fmtDate(draft.payDate || null)}`
              : ` · Received ${fmtDate(draft.receivedDate || null)}`}
          </p>
          <p className="j3-note">
            Record only; account balances do not change.
          </p>
          <div className="j3-actions">
            <button type="button" className="j3-btn ghost"
              disabled={busy !== ''}
              onClick={() => setReview(false)}>Back</button>
            <button type="button" className="j3-btn"
              disabled={busy !== ''} onClick={saveDraft}>
              {busy === 'save' ? 'Saving…' : 'Confirm and save'}</button>
          </div>
        </details>
      )}

      {isTest && <StockbitImport initData={initData}
        onChanged={onChanged} />}

      <Sheet open={pendingReceive !== null}
        title={pendingReceive
          ? `Mark dividend ${pendingReceive.ticker} `
            + `${idrRaw(pendingReceive.amount)} as received today?`
          : ''}
        description="Record only; account balances do not change. Money entering an account is still recorded through intake."
        confirmLabel="Mark received" cancelLabel="Cancel"
        onCancel={() => setPendingReceive(null)}
        onConfirm={() => {
          const p = pendingReceive
          setPendingReceive(null)
          if (p) receive(p.id, p.ticker, p.amount)
        }} />
    </div>
  )
}

/** Stockbit PDF import (TEST only; server 404s in production):
 *  upload -> draft -> explicit Confirm. Uploading writes
 *  nothing; account balances never move. */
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
        ? `Draft ready: ${d.rows.length} row(s) read. Nothing written yet; review, then Confirm.`
        : 'No rows could be read from that PDF. Nothing was written.')
    } catch (e) {
      toast.error(`Import draft failed: `
        + `${e instanceof Error ? e.message : 'unknown error'}. `
        + 'Nothing was written.')
    } finally { setBusy('') }
  }

  async function confirm() {
    if (!draft || busy) return
    setBusy('confirm')
    try {
      const r = await stockbitImportConfirm(initData, draft.rows)
      toast.success(
        `Import confirmed. Holdings updated: `
        + `${r.updated_tickers.join(', ') || 'none'}`
        + (r.skipped.length
          ? `. Skipped: ${r.skipped.map((x) => x.ticker).join(', ')}`
          : '')
        + '. Account balances unchanged.')
      setDraft(null)
      onChanged()
    } catch (e) {
      toast.error(`Import Confirm failed: `
        + `${e instanceof Error ? e.message : 'unknown error'}. `
        + 'Nothing was written.')
    } finally { setBusy('') }
  }

  return (
    <details className="j3-card" aria-label="Stockbit PDF import (TEST)"><summary className="j3-summary">Stockbit PDF import (TEST)<span className="j3-chev" aria-hidden="true">›</span></summary>
      <div className="j3-card-head">
        <span className="j3-badge warn">TEST</span>
      </div>
      <p className="j3-note">
        Upload a transaction-history PDF for a draft preview.
        Uploading writes nothing; only the Confirm button
        updates the holdings snapshot.
      </p>
      <label className="j3-file">Transaction-history PDF
        <input type="file" accept="application/pdf,.pdf"
          disabled={busy !== ''}
          onChange={(e) => onFile(e.target.files?.[0])} />
      </label>
      {busy === 'draft' && <p className="j3-note">Reading PDF…</p>}
      {draft && (<>
        {draft.already_imported && (
          <p className="j3-note j3-warn">
            This same file was already imported (dedupe);
            Confirming again will be rejected.</p>)}
        {draft.warnings.map((w) => (
          <p className="j3-note" key={w}>Warning: {w}</p>))}
        {draft.positions.length > 0 && (
          <div className="j3-rows">
            {draft.positions.map((pos) => (
              <div className="j3-row" key={pos.ticker}>
                <span><b>{pos.ticker}</b>
                  <small className="j3-sub">
                    {pos.quantity_shares.toLocaleString('en-GB')} shares
                    {' · '}average {pos.avg_cost === null
                      ? 'no data yet'
                      : idrRaw(Math.round(pos.avg_cost))}
                  </small></span>
                <span>{pos.blocked ? 'Blocked, partial history'
                  : pos.closed ? 'Closed, unchanged'
                  : 'Updated on Confirm'}</span>
              </div>
            ))}
          </div>)}
        <p className="j3-note">
          {draft.rows.length} row(s) read. Market prices are not
          in the file; they stay as no data yet until a verified
          price snapshot is recorded.
        </p>
        <div className="j3-actions">
          <button type="button" className="j3-btn ghost"
            disabled={busy !== ''}
            onClick={() => setDraft(null)}>Discard draft</button>
          <button type="button" className="j3-btn"
            disabled={busy !== '' || draft.rows.length === 0
              || draft.already_imported}
            onClick={confirm}>
            {busy === 'confirm' ? 'Confirming…' : 'Confirm import'}
          </button>
        </div>
      </>)}
    </details>
  )
}
