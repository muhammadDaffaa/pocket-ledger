import { useState } from 'react'
import {
  createDividend, markDividendReceived, setDividendTarget,
  type DividendSummary,
} from './api'
import { compactIdr, idr, idrRaw, isMasked } from './privacy'
import { useToast } from './toast'
import { Bar, Button, Card, Pill, Sheet } from './components'

/** Dividend card Variant A (catatan tabungan saham, 22 Dec 2026).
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

export default function DividendCard({ initData, dividend, isTest,
                                       onChanged }: {
  initData: string
  dividend: DividendSummary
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
  const pct = dividend.target_percent

  async function receive(id: number, ticker: string, amount: number) {
    if (busy) return
    setBusy(`recv-${id}`)
    try {
      const r = await markDividendReceived(initData, id)
      toast.success(r.already_received
        ? `Dividen ${ticker} sudah tercatat diterima — tidak dobel.`
        : `Dividen ${ticker} ${idrRaw(amount)} tercatat diterima.`)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menandai dividen ${ticker}: ${e instanceof Error ? e.message : 'unknown error'}. Tidak ada yang berubah.`)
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
      toast.success(`Dividen ${draft.ticker.trim().toUpperCase()} ${idrRaw(amount)} tercatat (${draft.status}).`)
      setDraft(null); setReview(false)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menyimpan dividen: ${e instanceof Error ? e.message : 'unknown error'}. Draft tetap di sini.`)
    } finally { setBusy('') }
  }

  async function saveTarget() {
    if (targetInput === null || busy) return
    const value = Number(targetInput.replace(/[^\d]/g, ''))
    if (!value) { toast.error('Target harus > 0.'); return }
    setBusy('target')
    try {
      await setDividendTarget(initData, value)
      toast.success(`Target dividen ${idrRaw(value)} tersimpan.`)
      setTargetInput(null)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menyimpan target: ${e instanceof Error ? e.message : 'unknown error'}.`)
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
        <span className="pl-card-title">🌱 Perjalanan</span>
        {isTest && <Pill tone="warn">TEST DUMMY</Pill>}
      </div>
      <p className="pl-muted pl-hint">Catatan tabungan saham</p>
      <Journey dividend={dividend} />
      <SavingsBuckets dividend={dividend} />
      <HoldingsViz dividend={dividend} />

      <div className="pl-dividend-hero">
        <p>✅ Received · Diterima YTD {dividend.year} (verified)</p>
        <strong>{idr(dividend.received_ytd_idr)}</strong>
        {dividend.target_idr ? (
          <>
            <div className="pl-dividend-target">
              <span>Target {idr(dividend.target_idr)}</span>
              <strong>{pct ?? 0}%</strong>
            </div>
            <Bar value={Math.min(100, pct ?? 0)} max={100}
              label="Progress target dividen" />
          </>
        ) : (
          <p className="pl-dividend-notarget">
            Target belum diatur</p>
        )}
      </div>

      <div className="pl-dividend-stats">
        <div>
          <span>Expected</span><small className="pl-muted">belum diterima</small>
          <strong className="pl-warn-amt">
            {idr(dividend.expected_total_idr)}</strong>
        </div>
        <div>
          <span>Estimasi / bln</span>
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
        {' / '}{dividend.estimate_inputs.months} bln, bukan janji.
        Yield MISSING sampai cost basis verified.</p>

      <h3>Dividen berikutnya</h3>
      {dividend.next.length === 0
        ? <p className="pl-muted pl-hint">
            Belum ada jadwal expected. Catat draft di bawah kalau ada jadwal baru.</p>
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
                Tandai diterima</Button>
            </div>
          </div>
        ))}

      {!draft && (
        <Button className="pl-btn-full pl-dividend-add"
          onClick={() => { setDraft({ ...EMPTY }); setReview(false) }}>
          + Catat dividen (draft → Confirm)</Button>
      )}

      {draft && !review && (
        <form className="pl-form pl-dividend-form"
          onSubmit={(e) => { e.preventDefault(); if (draftValid) setReview(true) }}>
          <label className="pl-field">Ticker
            <input value={draft.ticker} required maxLength={30}
              placeholder="mis. BBCA"
              onChange={(e) => setDraft({ ...draft, ticker: e.target.value })} />
          </label>
          <label className="pl-field">Nominal (Rp)
            <input value={draft.amount} required inputMode="numeric"
              placeholder="250000"
              onChange={(e) => setDraft({ ...draft, amount: e.target.value })} />
          </label>
          <label className="pl-field">Status
            <select value={draft.status}
              onChange={(e) => setDraft({
                ...draft,
                status: e.target.value as Draft['status'] })}>
              <option value="EXPECTED">Expected (jadwal)</option>
              <option value="RECEIVED">Received (sudah diterima)</option>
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
            <label className="pl-field">Tanggal terima
              <input type="date" value={draft.receivedDate} required
                onChange={(e) => setDraft({ ...draft, receivedDate: e.target.value })} />
            </label>
          )}
          <label className="pl-field">Catatan (optional)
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
          <p><strong>Confirm catatan dividen</strong></p>
          <p>{draft.ticker.trim().toUpperCase()} · {idrRaw(draftAmount)}
            {' · '}{draft.status}
            {draft.status === 'EXPECTED'
              ? ` · Cum ${fmtDate(draft.cumDate || null)} · Pay ${fmtDate(draft.payDate || null)}`
              : ` · Terima ${fmtDate(draft.receivedDate || null)}`}</p>
          <p className="pl-muted pl-hint">
            Catatan saja — saldo akun tidak berubah.</p>
          <div className="pl-dividend-actions">
            <Button variant="secondary"
              disabled={busy !== ''}
              onClick={() => setReview(false)}>⬅️ Back</Button>
            <Button disabled={busy !== ''} onClick={saveDraft}>
              {busy === 'save' ? 'Menyimpan…' : 'Confirm simpan'}</Button>
          </div>
        </div>
      )}

      {targetInput === null ? (
        <Button variant="secondary" className="pl-dividend-target-btn"
          onClick={() => setTargetInput(
            dividend.target_idr ? String(dividend.target_idr) : '')}>
          {dividend.target_idr ? 'Ubah target' : 'Atur target'}</Button>
      ) : (
        <div className="pl-dividend-target-form">
          <input value={targetInput} inputMode="numeric"
            aria-label="Target dividen (Rp)" placeholder="5000000"
            onChange={(e) => setTargetInput(e.target.value)} />
          <Button variant="secondary"
            onClick={() => setTargetInput(null)}>Cancel</Button>
          <Button disabled={busy !== ''} onClick={saveTarget}>
            Simpan target</Button>
        </div>
      )}

      <p className="pl-muted pl-dividend-gate">
        Received ≠ Expected ≠ Estimate</p>
      <Sheet open={pendingReceive !== null}
        title={pendingReceive
          ? `Tandai dividen ${pendingReceive.ticker} ${idrRaw(pendingReceive.amount)} sebagai diterima hari ini?`
          : ''}
        description="Catatan saja — saldo akun tidak berubah. Uang masuk akun tetap dicatat lewat intake."
        confirmLabel="Tandai diterima" cancelLabel="Batal"
        onCancel={() => setPendingReceive(null)}
        onConfirm={() => {
          const p = pendingReceive
          setPendingReceive(null)
          if (p) receive(p.id, p.ticker, p.amount)
        }} />
    </Card>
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

/** Saving sekarang (Alex, 24 Dec 2026): RDN + Saving RDPU/IDX/US
 *  live dari akun ledger. IDX/US = modal tercatat; nilai pasar
 *  di Saham yang dibeli -- jangan dijumlah dobel. */
function SavingsBuckets({ dividend }: { dividend: DividendSummary }) {
  const items = dividend.savings?.items ?? []
  if (!items.length) return null
  const totals = dividend.savings?.totals ?? {}
  return <section className="pl-savings" aria-label="Saving sekarang">
    <h3>🏦 Saving sekarang</h3>
    <p className="pl-muted pl-hint">Live dari akun Pocket Ledger.
      IDX/US = modal tercatat, nilai pasar di bawah — jangan
      dijumlah dobel.</p>
    {items.map((s) => <div className="pl-saving-row" key={s.name}>
      <div>
        <strong>{s.name}</strong>
        <small className="pl-muted">{s.label}
          {s.is_reserved ? ' · 🔒 reserved' : ''}</small>
      </div>
      <strong>{moneyNative(s.balance, s.currency)}</strong>
    </div>)}
    <p className="pl-muted pl-hint">
      Total tercatat:{' '}
      {Object.entries(totals).map(([cur, v]) =>
        `${cur} ${moneyNative(v, cur)}`).join(' · ')}
      {' '}(cash + modal, bukan nilai pasar)</p>
  </section>
}

function HoldingsViz({ dividend }: { dividend: DividendSummary }) {
  const [open, setOpen] = useState(false)
  const groups = dividend.holdings?.groups ?? []
  if (!groups.length) return null
  const tickers = groups.reduce((a, g) => a + g.items.length, 0)
  return <section className="pl-holdings" aria-label="Saham yang dibeli, growth, dan dividen">
    <button type="button" className="pl-home-collapse-head"
      aria-expanded={open} onClick={() => setOpen((v) => !v)}>
      <span className="pl-home-collapse-title">📈 Saham yang dibeli · {tickers} holding{tickers === 1 ? '' : 's'} · {groups.map((g) => g.currency).join(' + ')}</span>
      <span className="pl-home-collapse-action">{open ? 'Close ▾' : 'Open ▸'}</span>
    </button>
    {open && (<>
    <p className="pl-muted pl-hint">Snapshot verified per tanggal harga. IDR dan USD dipisah — tidak dicampur tanpa FX.</p>
    {groups.map((g) => <div className="pl-holding-group" key={g.currency}>
      <div className="pl-holding-total">
        <strong>{g.currency}</strong>
        <span>Modal priced {moneyNative(g.priced_cost_basis, g.currency)} → Nilai {moneyNative(g.priced_market_value, g.currency)}</span>
        <strong className={g.growth >= 0 ? 'pl-pos' : 'pl-neg'}>{moneyNative(g.growth, g.currency)} ({pctFmt(g.growth_percent)})</strong>
      </div>
      <p className="pl-muted pl-hint">Dividen diterima tercatat: {g.dividend_received === null ? 'MISSING / belum tercatat' : moneyNative(g.dividend_received, g.currency)}{g.missing_price_count ? ` · ${g.missing_price_count} harga MISSING, tidak masuk total priced` : ''}</p>
      {g.items.map((h) => <article className="pl-holding" key={`${h.market}-${h.ticker}`}>
        <div className="pl-holding-head"><strong>{h.ticker}</strong><span>{h.allocation_percent === null ? 'alokasi MISSING' : `${h.allocation_percent}% nilai ${g.currency}`}</span></div>
        <div className="pl-holding-bar" role="img" aria-label={`${h.ticker} alokasi ${h.allocation_percent ?? 'MISSING'} persen`}><div style={{ width: `${Math.min(100, h.allocation_percent ?? 0)}%` }} /></div>
        <dl>
          <div><dt>Qty / avg</dt><dd>{h.quantity.toLocaleString('id-ID', { maximumFractionDigits: 9 })} · {moneyNative(h.avg_cost, h.currency)}</dd></div>
          <div><dt>Harga terakhir</dt><dd>{h.last_price === null ? 'MISSING' : `${moneyNative(h.last_price, h.currency)} · ${fmtDate(h.price_date)}`}</dd></div>
          <div><dt>Modal → nilai</dt><dd>{moneyNative(h.cost_basis, h.currency)} → {moneyNative(h.market_value, h.currency)}</dd></div>
          <div><dt>Growth</dt><dd className={(h.growth ?? 0) >= 0 ? 'pl-pos' : 'pl-neg'}>{moneyNative(h.growth, h.currency)} ({pctFmt(h.growth_percent)})</dd></div>
          <div><dt>Dividen diterima</dt><dd>{h.dividend_received === null ? 'MISSING / belum tercatat' : `${moneyNative(h.dividend_received, h.currency)} · yield on cost ${pctFmt(h.dividend_yield_on_cost_percent)}`}</dd></div>
          {h.total_return !== null && <div><dt>Total return + dividen</dt><dd className={h.total_return >= 0 ? 'pl-pos' : 'pl-neg'}>{moneyNative(h.total_return, h.currency)} ({pctFmt(h.total_return_percent)})</dd></div>}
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
    : d.toLocaleDateString('id-ID', { month: 'short', year: '2-digit' })
}

/** Perjalanan (Alex, 24 Dec 2026): satu layar ringkasan dari
 *  dividen RECEIVED terverifikasi saja. Chart kumulatif per
 *  bulan + milestone otomatis; EXPECTED/estimate tidak masuk. */
function Journey({ dividend }: { dividend: DividendSummary }) {
  const j = dividend.journey
  if (!j) return null
  const max = Math.max(1, ...j.monthly.map((m) => m.cumulative_idr))
  const avgActive = j.months_active > 0
    ? Math.round(j.total_received_idr / j.months_active) : 0
  return (
    <section className="pl-journey" aria-label="Perjalanan dividen">
      <div className="pl-journey-hero">
        <p>Total dividen diterima (verified)</p>
        <strong>{idr(j.total_received_idr)}</strong>
        <small>{j.received_count}× diterima · {j.months_active} bulan aktif
          {avgActive > 0 && <> · rata-rata {idr(avgActive)}/bulan aktif</>}</small>
      </div>
      {j.monthly.length > 0 ? (<>
        <div className="pl-journey-chart" role="img"
          aria-label={`Kumulatif dividen ${j.monthly.length} bulan, terakhir ${idr(j.total_received_idr)}`}>
          {j.monthly.map((m, i) => (
            <div className="pl-journey-col" key={m.month}
              title={`${monthLabel(m.month)}: +${idr(m.amount_idr)} · kumulatif ${idr(m.cumulative_idr)}`}>
              <span className="pl-journey-val">
                {compactIdr(m.cumulative_idr)}</span>
              <div className={`pl-journey-bar${i === j.monthly.length - 1 ? ' is-last' : ''}`}
                style={{ height: `${Math.max(8, (m.cumulative_idr / max) * 84)}px` }} />
              <small>{monthLabel(m.month)}</small>
              <span className="pl-journey-delta">
                +{compactIdr(m.amount_idr)}</span>
            </div>
          ))}
        </div>
        <p className="pl-muted pl-hint pl-journey-caption">
          Bar = kumulatif · + = diterima bulan itu (RECEIVED saja)</p>
      </>      ) : (
        <p className="pl-muted pl-hint">
          Belum ada dividen diterima tercatat — perjalanan mulai
          dari catatan RECEIVED pertama.</p>
      )}
      {(j.first_received || j.best_month) && (
        <ul className="pl-journey-milestones">
          {j.first_received && (
            <li>🌱 Pertama: <strong>{j.first_received.ticker}</strong>
              {' '}{idr(j.first_received.amount_idr)}
              {' · '}{fmtDate(j.first_received.date)}</li>
          )}
          {j.best_month && (
            <li>🏆 Bulan terbesar: <strong>{monthLabel(j.best_month.month)}</strong>
              {' '}{idr(j.best_month.amount_idr)}</li>
          )}
        </ul>
      )}
    </section>
  )
}
