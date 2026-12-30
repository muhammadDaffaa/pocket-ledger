import { useState } from 'react'
import {
  createDividend, markDividendReceived, setDividendTarget,
  stockbitImportConfirm, stockbitImportDraft,
  type DividendSummary, type StockbitDraft,
} from './api'
import { idr, idrRaw, isMasked } from './privacy'
import { useToast } from './toast'
import { Bar, Button, Card, Pill, Segmented, Sheet } from './components'
import {
  groupTopSegments, StackLegend, StackedMonthlyBars, SummaryStrip,
} from './StackedChart'

/** Dividend card Variant A (stock savings record, 22 Dec 2026).
 *  Received != Expected != Estimate: hero counts RECEIVED only,
 *  expected is schedule, monthly figure is labelled ESTIMATE with
 *  inputs, yield stays MISSING until cost basis verified.
 *  Entry is draft -> review -> Confirm; never auto-write. */
const fmtDate = (iso: string | null) => {
  if (!iso) return '—'
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB',
        { day: 'numeric', month: 'short', year: 'numeric' })
}

type Draft = {
  ticker: string; amount: string; status: 'EXPECTED' | 'RECEIVED'
  cumDate: string; payDate: string; receivedDate: string; note: string
}
const EMPTY: Draft = {
  ticker: '', amount: '', status: 'EXPECTED',
  cumDate: '', payDate: '', receivedDate: '', note: '',
}

export function computeLadder(capital: number, yieldPct: number, target: number | null) {
  const estAnnual = capital * yieldPct / 100
  const steps = [100_000, 1_000_000, 10_000_000, ...(target && target > 10_000_000 ? [target] : [])]
  return steps.map((step) => ({
    step, estAnnual,
    progress: step > 0 ? Math.min(100, estAnnual / step * 100) : 0,
    reached: estAnnual >= step,
    capitalNeeded: yieldPct > 0 ? step / (yieldPct / 100) : 0,
    shortfall: Math.max(0, (yieldPct > 0 ? step / (yieldPct / 100) : 0) - capital),
  }))
}

export default function DividendCard({ initData, dividend, isTest,
                                       investmentCapital = 0, accounts = [], onChanged }: {
  initData: string
  dividend: DividendSummary
  investmentCapital?: number
  accounts?: { name: string; subtype?: string; balance_as_of: number; currency?: string }[]
  isTest: boolean
  onChanged: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [review, setReview] = useState(false)
  const [targetInput, setTargetInput] = useState<string | null>(null)
    // G8: mark-received confirmation via Sheet (was native confirm()).
  const [pendingReceive, setPendingReceive] = useState<
    { id: number; ticker: string; amount: number } | null>(null)
  const idrHoldings = dividend.holdings.groups.filter((g) => g.currency === 'IDR')
  const verifiedCost = idrHoldings.reduce((a, g) => a + g.priced_cost_basis, 0)
  const yoc = verifiedCost > 0 ? idrHoldings.flatMap((g) => g.items)
    .filter((i) => i.dividend_yield_on_cost_percent != null && i.cost_basis > 0)
    .reduce((a, i) => a + (i.dividend_yield_on_cost_percent ?? 0) * i.cost_basis, 0) / verifiedCost : 0
  const yieldPct = yoc > 0 ? Math.round(yoc * 10) / 10 : 5
  const yieldLabel = yoc > 0 ? `yield on cost ${yieldPct}%` : 'asumsi yield 5%'
  const ladder = computeLadder(investmentCapital, yieldPct, dividend.target_idr)
  const nextStep = ladder.find((r) => !r.reached)
  const rdn = accounts.find((a) => /rdn/i.test(a.name) && a.balance_as_of > 0)
  const negative = accounts.filter((a) => a.balance_as_of < 0)
  const missingDiv = idrHoldings.reduce((a, g) => a + (g.missing_dividend_count ?? 0), 0)
  const overdue = (dividend.next_dividend?.overdue ? 1 : 0)
  const maxAlloc = Math.max(0, ...idrHoldings.flatMap((g) => g.items.map((i) => i.allocation_percent ?? 0)))
  const insights = [
    ...(negative.length ? [{ t: 'Saldo negatif', d: `${negative.map((a) => a.name).join(', ')} perlu koreksi` }] : []),
    ...(missingDiv + overdue > 0 ? [{ t: 'Dividen belum tercatat', d: `${missingDiv + overdue} catatan perlu dicek` }] : []),
    ...(rdn ? [{ t: 'Kas RDN menganggur', d: `${idr(rdn.balance_as_of)} belum terinvestasi` }] : []),
    ...(maxAlloc > 40 ? [{ t: 'Konsentrasi tinggi', d: `Posisi terbesar ${Math.round(maxAlloc)}% portofolio` }] : []),
    ...(nextStep ? [{ t: 'Tangga berikutnya', d: `${idr(nextStep.step)}/tahun, kurang modal ±${idr(nextStep.shortfall)} (perkiraan)` }] : []),
  ].slice(0, 4)
  const pct = dividend.target_percent

  async function receive(id: number, ticker: string, amount: number) {
    if (busy) return
    setBusy(`recv-${id}`)
    try {
      const r = await markDividendReceived(initData, id)
      toast.success(r.already_received
        ? `Dividend ${ticker} already recorded as received — no duplicate.`
        : `Dividend ${ticker} ${idrRaw(amount)} recorded as received.`)
      onChanged()
    } catch (e) {
      toast.error(`Failed to mark dividend ${ticker} as received: ${e instanceof Error ? e.message : 'unknown error'}. Nothing has changed.`)
    } finally { setBusy('') }
  }

  async function saveDraft() {
    if (!draft || busy) return
    const amount = Number(draft.amount.replace(/[^\d]/g, ''))
    setBusy('save')
    try {
      await createDividend(initData, {
        ticker: draft.ticker.trim().toUpperCase(),
        amount_idr: amount,
        status: draft.status,
        cum_date: draft.cumDate || null,
        pay_date: draft.payDate || null,
        received_date: draft.status === 'RECEIVED'
          ? (draft.receivedDate || null) : null,
        note: draft.note.trim() || null,
      })
      toast.success(`Dividend ${draft.ticker.trim().toUpperCase()} ${idrRaw(amount)} recorded (${draft.status}).`)
      setDraft(null); setReview(false)
      onChanged()
    } catch (e) {
      toast.error(`Failed to save dividend: ${e instanceof Error ? e.message : 'unknown error'}. Your draft stays here.`)
    } finally { setBusy('') }
  }

  async function saveTarget() {
    if (targetInput === null || busy) return
    const value = Number(targetInput.replace(/[^\d]/g, ''))
    if (!value) { toast.error('Target must be > 0.'); return }
    setBusy('target')
    try {
      await setDividendTarget(initData, value)
      toast.success(`Dividend target ${idrRaw(value)} saved.`)
      setTargetInput(null)
      onChanged()
    } catch (e) {
      toast.error(`Failed to save target: ${e instanceof Error ? e.message : 'unknown error'}.`)
    } finally { setBusy('') }
  }

  const draftAmount = draft
    ? Number(draft.amount.replace(/[^\d]/g, '')) : 0
  const draftValid = !!draft && draft.ticker.trim() !== ''
    && draftAmount > 0
    && (draft.status === 'EXPECTED' || draft.receivedDate !== '')

  return (
    <Card className="pl-dividend" ariaLabel="Dividend">
      <div className="pl-dividend-head">
        <span className="pl-card-title">🌱 Journey</span>
        {isTest && <Pill tone="warn">TEST DUMMY</Pill>}
      </div>
      <p className="pl-muted pl-hint">Stock savings record</p>
      <section className="pl-dash-card pl-dash-tint-warn" aria-label="Dividend target">
        <div className="pl-dash-head">
          <span className="pl-dash-title">Dividend target <small>· per year</small></span>
          <Pill tone="warn">🎯 {dividend.year}</Pill>
        </div>
        <p className="pl-dash-sub">Received YTD {dividend.year} (verified)</p>
        <strong className="pl-dash-huge">{idr(dividend.received_ytd_idr)}</strong>
        {dividend.target_idr ? (<>
          <div className="pl-dash-progress">
            <Bar value={Math.min(100, pct ?? 0)} max={100}
              label="Dividend target progress" />
            <span className="pl-dash-pct">{pct ?? 0}%</span>
          </div>
          <div className="pl-dash-foot">
            <span>Target <strong>{idr(dividend.target_idr)}</strong></span>
            <span className="is-right">Remaining <strong>{idr(Math.max(0, dividend.target_idr - dividend.received_ytd_idr))}</strong></span>
          </div>
        </>) : (<>
          <div className="pl-dash-progress">
            <Bar value={dividend.received_ytd_idr}
              max={dividend.received_ytd_idr + dividend.expected_total_idr}
              label="Received share of received plus expected" />
            <span className="pl-dash-pct">
              {dividend.received_ytd_idr + dividend.expected_total_idr > 0
                ? `${Math.round((dividend.received_ytd_idr / (dividend.received_ytd_idr + dividend.expected_total_idr)) * 100)}%`
                : '—'}
            </span>
          </div>
          <div className="pl-dash-foot">
            <span>Target <strong>not set yet</strong></span>
            <span className="is-right">Expected <strong>{idr(dividend.expected_total_idr)}</strong> · not received</span>
          </div>
          <p className="pl-muted pl-hint">Progress shows received share of received + expected until a target is set.</p>
        </>)}
      </section>

      <PassiveIncome dividend={dividend} />
      <NextDividendCard dividend={dividend} />

      <div className="pl-dividend-stats">
        <div>
          <span>Expected</span><small className="pl-muted">not received yet</small>
          <strong className="pl-warn-amt">
            {idr(dividend.expected_total_idr)}</strong>
        </div>
        <div>
          <span>Estimate / month</span>
          <strong>{idr(dividend.estimate_monthly_idr)}*</strong>
        </div>
        <div>
          <span>Yield</span>
          <strong className="pl-muted">MISSING</strong>
        </div>
      </div>
      <p className="pl-muted pl-hint">
        *ESTIMATE — ({idr(dividend.estimate_inputs.received_ytd_idr)}
        {' + '}{idr(dividend.estimate_inputs.expected_total_idr)})
        {' / '}{dividend.estimate_inputs.months} months, not a promise.
        Yield MISSING until cost basis is verified.</p>
      <section className="pl-dash-card" aria-label="Journey ladder">
        <div className="pl-dash-head"><span className="pl-dash-title">Tangga dividen <small>· perkiraan</small></span></div>
        <p className="pl-muted pl-hint">Modal investasi {idr(investmentCapital)} × {yieldLabel} = perkiraan dividen {idr(investmentCapital * yieldPct / 100)}/tahun. Bukan janji; dividen pertama hanya dari catatan RECEIVED{dividend.journey?.first_received ? `: ${dividend.journey.first_received.ticker} ${idr(dividend.journey.first_received.amount_idr)}` : ' (belum ada)'}.</p>
        {ladder.map((r) => (
          <div key={r.step}>
            <div className="r"><span>{idr(r.step)}/tahun</span>
              <strong>{r.reached ? 'Tercapai (perkiraan)' : `${Math.round(r.progress)}%`}</strong></div>
            <Bar value={r.estAnnual} max={r.step} label={`Progress ${r.step}`} />
            {!r.reached && <small className="pl-muted">Kurang modal ±{idr(r.shortfall)} (perlu ±{idr(r.capitalNeeded)})</small>}
          </div>
        ))}
      </section>
      {insights.map((i) => (
        <section key={i.t} className="pl-dash-card" aria-label={i.t}>
          <strong>{i.t}</strong><p className="pl-muted pl-hint">{i.d}</p>
        </section>
      ))}

      <Journey dividend={dividend} />
      <DividendCalendar dividend={dividend} />
      <SavingsBuckets dividend={dividend} />
      <HoldingsViz dividend={dividend} />

      <h3>Next dividends</h3>
      {dividend.next.length === 0
        ? <p className="pl-muted pl-hint">
            No expected schedule yet. Record a draft below if there is a new schedule.</p>
        : dividend.next.map((n) => (
          <div className="pl-dividend-next" key={n.id}>
            <div>
              <strong>{n.ticker}</strong> <Pill tone="warn">⏳ Expected</Pill>
              <small className="pl-muted">
                Cum {fmtDate(n.cum_date)} · Pay {fmtDate(n.pay_date)}
              </small>
            </div>
            <div className="pl-dividend-next-amt">
              <strong>{idr(n.amount_idr)}</strong>
              <Button variant="secondary" className="pl-dividend-recv-btn"
                disabled={busy !== ''}
                onClick={() => setPendingReceive(
                  { id: n.id, ticker: n.ticker, amount: n.amount_idr })}>
                Mark received</Button>
            </div>
          </div>
        ))}

      {!draft && (
        <Button className="pl-btn-full pl-dividend-add"
          onClick={() => { setDraft({ ...EMPTY }); setReview(false) }}>
          + Record dividend (draft → Confirm)</Button>
      )}

      {draft && !review && (
        <form className="pl-form pl-dividend-form"
          onSubmit={(e) => { e.preventDefault(); if (draftValid) setReview(true) }}>
          <label className="pl-field">Ticker
            <input value={draft.ticker} required maxLength={30}
              placeholder="e.g. BBCA"
              onChange={(e) => setDraft({ ...draft, ticker: e.target.value })} />
          </label>
          <label className="pl-field">Amount (Rp)
            <input value={draft.amount} required inputMode="numeric"
              placeholder="250000"
              onChange={(e) => setDraft({ ...draft, amount: e.target.value })} />
          </label>
          <label className="pl-field">Status
            <select value={draft.status}
              onChange={(e) => setDraft({
                ...draft,
                status: e.target.value as Draft['status'] })}>
              <option value="EXPECTED">Expected (scheduled)</option>
              <option value="RECEIVED">Received (already received)</option>
            </select>
          </label>
          {draft.status === 'EXPECTED' ? (<>
            <label className="pl-field">Cum date
              <input type="date" value={draft.cumDate}
                onChange={(e) => setDraft({ ...draft, cumDate: e.target.value })} />
            </label>
            <label className="pl-field">Pay date
              <input type="date" value={draft.payDate}
                onChange={(e) => setDraft({ ...draft, payDate: e.target.value })} />
            </label>
          </>) : (
            <label className="pl-field">Received date
              <input type="date" value={draft.receivedDate} required
                onChange={(e) => setDraft({ ...draft, receivedDate: e.target.value })} />
            </label>
          )}
          <label className="pl-field">Note (optional)
            <input value={draft.note} maxLength={500}
              onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
          </label>
          <div className="pl-dividend-actions">
            <Button variant="secondary"
              onClick={() => setDraft(null)}>Cancel draft</Button>
            <Button type="submit"
              disabled={!draftValid}>Review draft</Button>
          </div>
        </form>
      )}

      {draft && review && (
        <div className="pl-confirm pl-dividend-review">
          <p><strong>Confirm dividend record</strong></p>
          <p>{draft.ticker.trim().toUpperCase()} · {idrRaw(draftAmount)}
            {' · '}{draft.status}
            {draft.status === 'EXPECTED'
              ? ` · Cum ${fmtDate(draft.cumDate || null)} · Pay ${fmtDate(draft.payDate || null)}`
              : ` · Received ${fmtDate(draft.receivedDate || null)}`}</p>
          <p className="pl-muted pl-hint">
            Record only — account balances do not change.</p>
          <div className="pl-dividend-actions">
            <Button variant="secondary"
              disabled={busy !== ''}
              onClick={() => setReview(false)}>⬅️ Back</Button>
            <Button disabled={busy !== ''} onClick={saveDraft}>
              {busy === 'save' ? 'Saving…' : 'Confirm save'}</Button>
          </div>
        </div>
      )}

      {targetInput === null ? (
        <Button variant="secondary" className="pl-dividend-target-btn"
          onClick={() => setTargetInput(
            dividend.target_idr ? String(dividend.target_idr) : '')}>
          {dividend.target_idr ? 'Change target' : 'Set target'}</Button>
      ) : (
        <div className="pl-dividend-target-form">
          <input value={targetInput} inputMode="numeric"
            aria-label="Dividend target (Rp)" placeholder="5000000"
            onChange={(e) => setTargetInput(e.target.value)} />
          <Button variant="secondary"
            onClick={() => setTargetInput(null)}>Cancel</Button>
          <Button disabled={busy !== ''} onClick={saveTarget}>
            Save target</Button>
        </div>
      )}

      {isTest && (
        <StockbitImport initData={initData} onChanged={onChanged} />)}
      <p className="pl-muted pl-dividend-gate">
        Received ≠ Expected ≠ Estimate</p>
      <Sheet open={pendingReceive !== null}
        title={pendingReceive
          ? `Mark dividend ${pendingReceive.ticker} ${idrRaw(pendingReceive.amount)} as received today?`
          : ''}
        description="Record only — account balances do not change. Money entering an account is still recorded through intake."
        confirmLabel="Mark received" cancelLabel="Cancel"
        onCancel={() => setPendingReceive(null)}
        onConfirm={() => {
          const p = pendingReceive
          setPendingReceive(null)
          if (p) receive(p.id, p.ticker, p.amount)
        }} />
    </Card>
  )
}


type PassivePeriod = 'day' | 'month' | 'year'

/** Average RECEIVED dividend pace. Year = received YTD itself,
 *  never an annualized projection; expected excluded. */
function PassiveIncome({ dividend }: { dividend: DividendSummary }) {
  const [period, setPeriod] = useState<PassivePeriod>('day')
  const now = new Date()
  const sameYear = now.getFullYear() === dividend.year
  const start = new Date(dividend.year, 0, 1)
  const end = sameYear ? now : new Date(dividend.year, 11, 31)
  const days = Math.max(1, Math.floor((end.getTime() - start.getTime()) / 86_400_000) + 1)
  const months = sameYear ? now.getMonth() + 1 : 12
  const value = period === 'day'
    ? Math.round(dividend.received_ytd_idr / days)
    : period === 'month'
      ? Math.round(dividend.received_ytd_idr / months)
      : dividend.received_ytd_idr
  const label = period === 'day' ? 'per day' : period === 'month' ? 'per month' : 'this year'
  return (
    <section className="pl-dash-card pl-dash-tint-mint" aria-label="Passive income from received dividends">
      <div className="pl-dash-head">
        <span className="pl-dash-title">Passive income</span>
        <span className="pl-dash-seg">
          <Segmented ariaLabel="Passive income period" value={period}
            onChange={setPeriod}
            options={[
              { id: 'day', label: 'Day' },
              { id: 'month', label: 'Month' },
              { id: 'year', label: 'Year' },
            ]} />
        </span>
      </div>
      <strong className="pl-dash-huge">{idr(value)}</strong>
      <p className="pl-dash-sub">Average received {label} · RECEIVED only, expected excluded</p>
      <div className="pl-dash-foot">
        <span>Received <strong>{dividend.received_count}×</strong></span>
        <span className="is-right">Received YTD <strong>{idr(dividend.received_ytd_idr)}</strong></span>
      </div>
    </section>
  )
}

const moneyNative = (n: number | null, currency: string) => {
  if (n === null) return 'MISSING'
  if (isMasked()) return currency === 'USD' ? '$••••' : 'Rp••••••'
  return currency === 'USD'
    ? `${n < 0 ? '-' : ''}$${Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : idrRaw(Math.round(n))
}
const pctFmt = (n: number | null) => n === null ? 'MISSING' : `${n > 0 ? '+' : ''}${n.toLocaleString('id-ID', { maximumFractionDigits: 2 })}%`

/** Current savings (Alex, 24 Dec 2026): RDN + Saving RDPU/IDX/US
 *  live from ledger accounts. IDX/US = recorded capital; market
 *  value is under Stocks bought -- do not add them twice. */
function SavingsBuckets({ dividend }: { dividend: DividendSummary }) {
  const items = dividend.savings?.items ?? []
  if (!items.length) return null
  const totals = dividend.savings?.totals ?? {}
  return <section className="pl-savings" aria-label="Current savings">
    <h3>🏦 Current savings</h3>
    <p className="pl-muted pl-hint">Live from Pocket Ledger accounts.
      IDX/US = recorded capital, market value below — do not
      add them twice.</p>
    {items.map((s) => <div className="pl-saving-row" key={s.name}>
      <div>
        <strong>{s.name}</strong>
        <small className="pl-muted">{s.label}
          {s.is_reserved ? ' · 🔒 reserved' : ''}</small>
      </div>
      <strong>{moneyNative(s.balance, s.currency)}</strong>
    </div>)}
    <p className="pl-muted pl-hint">
      Recorded total:{' '}
      {Object.entries(totals).map(([cur, v]) =>
        `${cur} ${moneyNative(v, cur)}`).join(' · ')}
      {' '}(cash + capital, not market value)</p>
  </section>
}

function HoldingsViz({ dividend }: { dividend: DividendSummary }) {
  const [open, setOpen] = useState(false)
  const groups = dividend.holdings?.groups ?? []
  if (!groups.length) return null
  const tickers = groups.reduce((a, g) => a + g.items.length, 0)
  return <section className="pl-holdings" aria-label="Stocks bought, growth, and dividends">
    <button type="button" className="pl-home-collapse-head"
      aria-expanded={open} onClick={() => setOpen((v) => !v)}>
      <span className="pl-home-collapse-title">📈 Stocks bought · {tickers} holding{tickers === 1 ? '' : 's'} · {groups.map((g) => g.currency).join(' + ')}</span>
      <span className="pl-home-collapse-action">{open ? 'Close ▾' : 'Open ▸'}</span>
    </button>
    {open && (<>
    <p className="pl-muted pl-hint">Verified snapshot as of the price date. IDR and USD are kept separate — not mixed without FX.</p>
    {groups.map((g) => <div className="pl-holding-group" key={g.currency}>
      <div className="pl-holding-total">
        <strong>{g.currency}</strong>
        <span>Priced capital {moneyNative(g.priced_cost_basis, g.currency)} → Value {moneyNative(g.priced_market_value, g.currency)}</span>
        <strong className={g.growth > 0 ? 'pl-pos' : g.growth < 0 ? 'pl-neg' : 'pl-muted'}>{moneyNative(g.growth, g.currency)} ({pctFmt(g.growth_percent)})</strong>
      </div>
      <p className="pl-muted pl-hint">Snapshot price date: {g.snapshot_date ? fmtDate(g.snapshot_date) : 'MISSING'} · Recorded dividends received: {g.dividend_received === null ? 'MISSING / not recorded yet' : moneyNative(g.dividend_received, g.currency)}{g.missing_price_count ? ` · ${g.missing_price_count} price${g.missing_price_count === 1 ? '' : 's'} MISSING, excluded from the priced total` : ''}</p>
      <p className="pl-holding-total-return">Total return incl. received dividends (priced holdings):{' '}
        {g.total_return === null || g.total_return === undefined
          ? <strong className="pl-muted">MISSING{g.missing_dividend_count ? ` — dividend figure missing for ${g.missing_dividend_count} priced holding${g.missing_dividend_count === 1 ? '' : 's'}` : ''}</strong>
          : <strong className={g.total_return > 0 ? 'pl-pos' : g.total_return < 0 ? 'pl-neg' : 'pl-muted'}>{moneyNative(g.total_return, g.currency)} ({pctFmt(g.total_return_percent ?? null)})</strong>}
      </p>
      {g.items.map((h) => <article className="pl-holding" key={`${h.market}-${h.ticker}`}>
        <div className="pl-holding-head"><strong>{h.ticker}</strong><span>{h.allocation_percent === null ? 'allocation MISSING' : `${h.allocation_percent}% of ${g.currency} value`}</span></div>
        <div className="pl-holding-bar" role="img" aria-label={`${h.ticker} allocation ${h.allocation_percent ?? 'MISSING'} percent`}><div style={{ width: `${Math.min(100, h.allocation_percent ?? 0)}%` }} /></div>
        <dl>
          <div><dt>Qty / avg</dt><dd>{h.quantity.toLocaleString('id-ID', { maximumFractionDigits: 9 })} · {moneyNative(h.avg_cost, h.currency)}</dd></div>
          <div><dt>Last price</dt><dd>{h.last_price === null ? 'MISSING' : `${moneyNative(h.last_price, h.currency)} · ${fmtDate(h.price_date)}`}</dd></div>
          <div><dt>Capital → value</dt><dd>{moneyNative(h.cost_basis, h.currency)} → {moneyNative(h.market_value, h.currency)}</dd></div>
          <div><dt>Growth</dt><dd className={(h.growth ?? 0) > 0 ? 'pl-pos' : (h.growth ?? 0) < 0 ? 'pl-neg' : 'pl-muted'}>{moneyNative(h.growth, h.currency)} ({pctFmt(h.growth_percent)})</dd></div>
          <div><dt>Dividends received</dt><dd>{h.dividend_received === null ? 'MISSING / not recorded yet' : `${moneyNative(h.dividend_received, h.currency)} · yield on cost ${pctFmt(h.dividend_yield_on_cost_percent)}`}</dd></div>
          <div><dt>Total return + dividends</dt><dd className={h.total_return === null ? 'pl-muted' : h.total_return > 0 ? 'pl-pos' : h.total_return < 0 ? 'pl-neg' : 'pl-muted'}>{h.total_return === null ? 'MISSING' : `${moneyNative(h.total_return, h.currency)} (${pctFmt(h.total_return_percent)})`}</dd></div>
        </dl>
        {h.source_note && <p className="pl-muted pl-hint">{h.source_note}</p>}
      </article>)}
    </div>)}
    </>)}
  </section>
}

const monthLabel = (ym: string) => {
  const d = new Date(`${ym}-01T00:00:00`)
  return Number.isNaN(d.getTime()) ? ym
    : d.toLocaleDateString('en-GB', { month: 'short', year: '2-digit' })
}

/** Journey (Alex, 24 Dec 2026; stacked by ticker 28 Dec 2026):
 *  one summary screen from verified RECEIVED dividends only.
 *  Monthly bars stack by ticker (top 5 + Other, grouped in the
 *  UI from backend segments; older payloads without segments
 *  fall back to one honest "Received" segment). EXPECTED and
 *  estimates never enter. Yield on cost stays MISSING: journey
 *  receipts are not tied to a verified cost basis per ticker. */
function Journey({ dividend }: { dividend: DividendSummary }) {
  const j = dividend.journey
  const [sel, setSel] = useState<number | null>(null)
  if (!j) return null
  const avgActive = j.months_active > 0
    ? Math.round(j.total_received_idr / j.months_active) : 0
  const tickerTotals = j.tickers ?? (() => {
    const totals = new Map<string, number>()
    for (const m of j.monthly) {
      for (const seg of m.segments ?? []) {
        totals.set(seg.ticker,
          (totals.get(seg.ticker) ?? 0) + seg.amount_idr)
      }
    }
    return [...totals].map(([ticker, total_idr]) => ({ ticker, total_idr }))
      .sort((a, b) => b.total_idr - a.total_idr)
  })()
  const legend = groupTopSegments(
    tickerTotals.map((t) => ({ name: t.ticker, amount: t.total_idr })))
  const colorOf = new Map(legend.map((s) => [s.name, s.color]))
  const months = j.monthly.map((m) => {
    const grouped = m.segments?.length
      ? groupTopSegments(m.segments.map((seg) => ({
          name: seg.ticker, amount: seg.amount_idr })))
      : [{ name: 'Received', amount: m.amount_idr,
           color: 'var(--chart-1)' }]
    return {
      key: m.month, label: monthLabel(m.month),
      shortLabel: monthLabel(m.month).slice(0, 3),
      total: m.amount_idr, cumulative: m.cumulative_idr,
      segments: grouped.map((seg) => ({
        ...seg,
        color: colorOf.get(seg.name) ?? seg.color,
      })),
    }
  })
  const selected = sel !== null ? months[sel] : null
  return (
    <section className="pl-journey" aria-label="Dividend journey">
      <div className="pl-journey-hero">
        <p>Total dividends received (verified)</p>
        <strong>{idr(j.total_received_idr)}</strong>
        <small>{j.received_count}× received · {j.months_active} active month{j.months_active === 1 ? '' : 's'}
          {avgActive > 0 && <> · average {idr(avgActive)}/active month</>}</small>
      </div>
      {months.length > 0 ? (<>
        <SummaryStrip label="Monthly received summary" items={[
          <><strong>{idr(j.total_received_idr)}</strong> total</>,
          <><strong>{idr(avgActive)}</strong> / active month</>,
          ...(j.best_month ? [<>Peak <strong>
            {monthLabel(j.best_month.month)}</strong>{' '}
            {idr(j.best_month.amount_idr)}</>] : []),
          <>Yield on cost <strong>MISSING</strong></>,
        ]} />
        <StackedMonthlyBars months={months} selected={sel}
          onSelect={setSel}
          ariaLabel={`Monthly received dividends stacked by ticker over ${months.length} months, total ${idr(j.total_received_idr)}. Tap a month for values; data table below.`} />
        {legend.length > 0 && (
          <StackLegend items={legend.map((s) => ({
            name: s.name, color: s.color,
            detail: `${idr(s.amount)} · ${j.total_received_idr > 0
              ? Math.round((s.amount / j.total_received_idr) * 100)
              : 0}%`,
          }))} />)}
        {selected ? (
          <p className="pl-stack-tooltip" aria-live="polite">
            <strong>{selected.label}</strong>
            {' · received '}<strong>{idr(selected.total)}</strong>
            {selected.segments.filter((s) => s.amount > 0)
              .map((s) => (
                <span key={s.name}> · {s.name} {idr(s.amount)}</span>
              ))}
            {' · cumulative '}{idr(selected.cumulative)}
          </p>
        ) : (
          <p className="pl-muted pl-hint pl-journey-caption">
            Bar = received that month, stacked by ticker (top 5 +
            Other) · tap a month for values + cumulative ·
            RECEIVED only</p>
        )}
        <details className="pl-ins-details">
          <summary>Data table — monthly received by ticker</summary>
          <div className="pl-ins-tablewrap">
            <table className="pl-ins-table">
              <thead><tr>
                <th scope="col">Month</th>
                {legend.map((s) => (
                  <th key={s.name} scope="col">{s.name}</th>))}
                <th scope="col">Total</th>
                <th scope="col">Cumulative</th>
              </tr></thead>
              <tbody>
                {months.map((m) => (
                  <tr key={m.key}>
                    <th scope="row">{m.label}</th>
                    {legend.map((s) => (
                      <td key={s.name}>{idr(
                        m.segments.find((x) => x.name === s.name)
                          ?.amount ?? 0)}</td>))}
                    <td>{idr(m.total)}</td>
                    <td>{idr(m.cumulative)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </>) : (
        <p className="pl-muted pl-hint">
          No received dividends recorded yet — the journey starts
          with the first RECEIVED record.</p>
      )}
      {(j.first_received || j.best_month) && (
        <ul className="pl-journey-milestones">
          {j.first_received && (
            <li>🌱 First: <strong>{j.first_received.ticker}</strong>
              {' '}{idr(j.first_received.amount_idr)}
              {' · '}{fmtDate(j.first_received.date)}</li>
          )}
          {j.best_month && (
            <li>🏆 Biggest month: <strong>{monthLabel(j.best_month.month)}</strong>
              {' '}{idr(j.best_month.amount_idr)}</li>
          )}
        </ul>
      )}
    </section>
  )
}

/** Next-dividend card (widget equivalent inside the Mini App):
 *  earliest EXPECTED schedule with countdowns. Expected is not
 *  received; overdue schedules are flagged, never auto-received. */
function NextDividendCard({ dividend }: { dividend: DividendSummary }) {
  const n = dividend.next_dividend
  if (n === undefined) return null
  if (n === null) return (
    <section className="pl-next-div" aria-label="Next dividend">
      <span className="pl-dash-title">🔔 Next dividend</span>
      <p className="pl-muted pl-hint">
        No announced schedule recorded yet — nothing to count down.</p>
    </section>
  )
  const countdown = n.days_until_pay === null
    ? 'pay date MISSING'
    : n.overdue
      ? `pay date passed ${Math.abs(n.days_until_pay)}d ago — still EXPECTED, mark received only when the cash lands`
      : n.days_until_pay === 0 ? 'pays today (expected)'
      : `in ${n.days_until_pay} day${n.days_until_pay === 1 ? '' : 's'}`
  return (
    <section className="pl-next-div" aria-label="Next dividend">
      <div className="pl-dash-head">
        <span className="pl-dash-title">🔔 Next dividend</span>
        <Pill tone="warn">⏳ Expected · not received</Pill>
      </div>
      <strong className="pl-dash-huge">{n.ticker} · {idr(n.amount_idr)}</strong>
      <p className="pl-dash-sub">
        Cum {fmtDate(n.cum_date)} · Pay {fmtDate(n.pay_date)} · {countdown}
      </p>
    </section>
  )
}

/** Dividend calendar: EXPECTED (announced) and RECEIVED in
 *  separate columns, never summed. Projection shows its basis
 *  or says there is no estimate. */
function DividendCalendar({ dividend }: { dividend: DividendSummary }) {
  const cal = dividend.calendar
  if (!cal) return null
  const proj = cal.projection
  return (
    <section className="pl-div-calendar" aria-label="Dividend calendar">
      <h3>🗓️ Dividend calendar</h3>
      {cal.months.length === 0
        ? <p className="pl-muted pl-hint">
            No dated dividend records yet.</p>
        : (
          <div className="pl-ins-tablewrap">
            <table className="pl-ins-table">
              <thead><tr>
                <th scope="col">Month</th>
                <th scope="col">Expected (announced)</th>
                <th scope="col">Received (verified)</th>
              </tr></thead>
              <tbody>
                {cal.months.map((m) => (
                  <tr key={m.month}>
                    <th scope="row">{monthLabel(m.month)}</th>
                    <td>{m.expected_count
                      ? `${idr(m.expected_idr)} · ${m.expected.map((e) => e.ticker).join(', ')}`
                      : '—'}</td>
                    <td>{m.received_count
                      ? `${idr(m.received_idr)} · ${m.received.map((e) => e.ticker).join(', ')}`
                      : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>)}
      {cal.undated_expected_count > 0 && (
        <p className="pl-muted pl-hint">
          {cal.undated_expected_count} expected record
          {cal.undated_expected_count === 1 ? '' : 's'} without a
          cum/pay date — not placed on the calendar.</p>)}
      <p className="pl-muted pl-hint">
        {proj.status === 'ESTIMATE'
          ? <>Projection ESTIMATE: {idr(proj.monthly_idr ?? 0)}/month
              from {idr(proj.next_12m_expected_idr)} announced
              expected over the next 12 months
              ({proj.announced_count} schedule
              {proj.announced_count === 1 ? '' : 's'}). {proj.basis}</>
          : <>Projection: no estimate. {proj.basis}</>}
      </p>
    </section>
  )
}

/** Stockbit PDF import (DEVTEST only; server 404s in
 *  production). Upload -> draft preview -> explicit Confirm.
 *  Nothing is written by uploading, and ledger balances never
 *  move: confirm only upserts holding snapshots. */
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
        ? `Draft ready: ${d.rows.length} rows read. Nothing written yet — review, then Confirm.`
        : 'No rows could be read from that PDF. Nothing written.')
    } catch (e) {
      toast.error(`Import draft failed: ${e instanceof Error ? e.message : 'unknown error'}. Nothing written.`)
    } finally { setBusy('') }
  }

  async function confirm() {
    if (!draft || busy) return
    setBusy('confirm')
    try {
      const r = await stockbitImportConfirm(initData, draft.rows)
      toast.success(
        `Import confirmed. Holdings updated: ${r.updated_tickers.join(', ') || 'none'}`
        + (r.skipped.length
          ? `. Skipped: ${r.skipped.map((x) => x.ticker).join(', ')}`
          : '')
        + '. Account balances unchanged.')
      setDraft(null)
      onChanged()
    } catch (e) {
      toast.error(`Import confirm failed: ${e instanceof Error ? e.message : 'unknown error'}. Nothing written.`)
    } finally { setBusy('') }
  }

  return (
    <section className="pl-stockbit-import"
      aria-label="Stockbit PDF import (DEVTEST)">
      <h3>📄 Stockbit PDF import <Pill tone="warn">DEVTEST</Pill></h3>
      <p className="pl-muted pl-hint">
        Upload a transaction-history PDF to preview a draft.
        Uploading writes nothing; only the Confirm button below
        updates holding snapshots. Account balances never move.</p>
      <label className="pl-field">Transaction-history PDF
        <input type="file" accept="application/pdf,.pdf"
          disabled={busy !== ''}
          onChange={(e) => onFile(e.target.files?.[0])} />
      </label>
      {busy === 'draft' && <p className="pl-muted pl-hint">Reading PDF…</p>}
      {draft && (<>
        {draft.already_imported && (
          <p className="pl-warn-amt">
            This exact file was already imported (dedupe) —
            confirming again will be rejected.</p>)}
        {draft.warnings.map((w) => (
          <p className="pl-muted pl-hint" key={w}>⚠️ {w}</p>))}
        {draft.positions.length > 0 && (
          <div className="pl-ins-tablewrap">
            <table className="pl-ins-table">
              <thead><tr>
                <th scope="col">Ticker</th><th scope="col">Shares</th>
                <th scope="col">Avg cost</th><th scope="col">Status</th>
              </tr></thead>
              <tbody>
                {draft.positions.map((pos) => (
                  <tr key={pos.ticker}>
                    <th scope="row">{pos.ticker}</th>
                    <td>{pos.quantity_shares.toLocaleString('id-ID')}</td>
                    <td>{pos.avg_cost === null
                      ? 'MISSING' : idrRaw(Math.round(pos.avg_cost))}</td>
                    <td>{pos.blocked ? 'Blocked — partial history'
                      : pos.closed ? 'Closed — left unchanged'
                      : 'Will update on Confirm'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>)}
        <p className="pl-muted pl-hint">
          {draft.rows.length} rows read
          {draft.rows.some((r) => r.duplicate_in_file)
            ? ' (exact duplicates excluded)' : ''}.
          Market price is not in the file — it stays MISSING
          until a verified snapshot price is recorded.</p>
        <div className="pl-dividend-actions">
          <Button variant="secondary" disabled={busy !== ''}
            onClick={() => setDraft(null)}>Cancel draft</Button>
          <Button disabled={busy !== '' || draft.rows.length === 0
              || draft.already_imported}
            onClick={confirm}>
            {busy === 'confirm' ? 'Confirming…' : 'Confirm import'}</Button>
        </div>
      </>)}
    </section>
  )
}
