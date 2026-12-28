import { useEffect, useRef, useState } from 'react'
import {
  closeReimbursementClaim, deleteReimbursementSettlement,
  getReimbursementClaim, listReimbursementClaims,
  settleReimbursementClaim, updateReimbursementSettlement,
  type MiniAppSummary, type ReimbursementClaim,
  type ReimbursementSettlement,
} from './api'
import { idr, idrRaw } from './privacy'
import {
  claimStatusClass, claimStatusLabel, settlementSuccessMessage,
  sortClaimsOldestFirst, splitPayment,
} from './reimbursement'
import { useToast } from './toast'
import { Card, Sheet } from './components'

/** Wife reimbursement UI (20 Dec 2026): claim list/detail + pay
 *  sheet. The wife is never an account — no wife balance is shown
 *  anywhere; only the household claim numbers. Display amounts go
 *  through privacy.ts (mask 🐵/🙈); idrRaw only for the amount being
 *  typed/confirmed and transient success/fail popups. */

const fmtDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB',
        { day: 'numeric', month: 'short', year: 'numeric' })
}
const todayIso = () => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date())
const newKey = () => crypto.randomUUID().replaceAll('-', '')
const errText = (e: unknown) =>
  e instanceof Error && e.message ? e.message : 'unknown error'

export type SourceAccount = {
  account_id: number; name: string; balance: number; isLiability: boolean
}

export function toSourceAccounts(
  assets: MiniAppSummary['position']['asset_accounts'],
  liabilities: MiniAppSummary['position']['liability_accounts'],
): SourceAccount[] {
  return [
    ...assets.filter((a) => a.active !== false && a.currency !== 'USD')
      .map((a) => ({ account_id: a.account_id, name: a.name,
                     balance: a.balance_as_of, isLiability: false })),
    ...liabilities.filter((l) => l.active !== false)
      .map((l) => ({ account_id: l.account_id, name: l.name,
                     balance: l.balance_as_of, isLiability: true })),
  ]
}

/** Home strip: only when outstanding > 0. Mask respected via idr(). */
export function ReimbursementStrip({ amount, claimCount, onOpen }: {
  amount: number; claimCount: number; onOpen: () => void
}) {
  if (amount <= 0) return null
  return (
    <button type="button" className="pl-reimb-strip" onClick={onOpen}
      aria-label={`Reimburse istri ${idr(amount)}, ${claimCount} klaim — buka daftar klaim`}>
      <span>🧾 Reimburse istri <strong>{idr(amount)}</strong>
        {' '}· {claimCount} klaim</span>
      <span aria-hidden="true">›</span>
    </button>
  )
}

export default function ReimbursementPanel({ initData, sources,
  liquidTotal, onBack, onChanged }: {
  initData: string
  sources: SourceAccount[]
  liquidTotal: number
  onBack: () => void
  onChanged: () => void
}) {
  const toast = useToast()
  const [claims, setClaims] = useState<ReimbursementClaim[] | null>(null)
  const [total, setTotal] = useState(0)
  const [count, setCount] = useState(0)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)

  const loadList = () => {
    setError('')
    listReimbursementClaims(initData)
      .then((r) => {
        setClaims(sortClaimsOldestFirst(r.claims))
        setTotal(r.outstanding_total)
        setCount(r.outstanding_count)
      })
      .catch((e) => {
        const m = errText(e)
        setError(m)
        toast.error(`Gagal memuat klaim reimburse: ${m}. Tap Retry.`)
      })
  }
  useEffect(loadList, [initData]) // eslint-disable-line

  if (selectedId !== null) {
    return (
      <ClaimDetail initData={initData} claimId={selectedId}
        sources={sources} liquidTotal={liquidTotal}
        onBack={() => { setSelectedId(null); loadList() }}
        onChanged={() => { onChanged(); loadList() }} />
    )
  }

  return (
    <Card>
      <button type="button" className="pl-btn pl-btn-secondary pl-reimb-back"
        onClick={onBack}>‹ Kembali</button>
      <h2>🧾 Reimburse istri</h2>
      {error && (
        <div className="pl-state pl-state-error" role="alert">
          <p>{error}</p>
          <button type="button" className="pl-btn pl-btn-secondary"
            onClick={loadList}>↻ Retry</button>
        </div>)}
      {!error && claims === null && (
        <p className="pl-muted" role="status" aria-busy="true">
          Memuat klaim…</p>)}
      {claims !== null && (<>
        <div className="pl-row">
          <span>Belum dibayar</span>
          <strong>{idr(total)} · {count} klaim</strong>
        </div>
        {claims.length === 0 && (
          <p className="pl-muted pl-hint">
            📭 Belum ada klaim. Tambah expense dengan
            “Dibayar pakai: Uang istri (reimburse)”.</p>)}
        {claims.map((c) => (
          <button type="button" key={c.id}
            className="pl-row pl-row-button pl-reimb-claim-row"
            onClick={() => setSelectedId(c.id)}
            aria-label={`Klaim ${c.category_name ?? ''} ${idr(c.amount)}, ${claimStatusLabel(c)}, sisa ${idr(c.outstanding_amount)}`}>
            <span>
              {c.description || c.category_name || 'Klaim reimburse'}
              <br />
              <small className="pl-muted">
                {c.category_name ?? '—'} · {fmtDate(c.purchase_date)}
                {' '}· via istri</small>
              <br />
              <span className={claimStatusClass(c.status)}>
                {claimStatusLabel(c)}</span>
            </span>
            <span className="pl-reimb-claim-amt">
              <strong>{idr(c.amount)}</strong>
              {c.outstanding_amount > 0 && (
                <><br /><small className="pl-muted">
                  sisa {idr(c.outstanding_amount)}</small></>)}
            </span>
          </button>
        ))}
      </>)}
    </Card>
  )
}

function ClaimDetail({ initData, claimId, sources, liquidTotal,
  onBack, onChanged }: {
  initData: string; claimId: number; sources: SourceAccount[]
  liquidTotal: number; onBack: () => void; onChanged: () => void
}) {
  const toast = useToast()
  const [claim, setClaim] = useState<ReimbursementClaim | null>(null)
  const [error, setError] = useState('')
  const [paying, setPaying] = useState(false)
  const [editing, setEditing] =
    useState<ReimbursementSettlement | null>(null)
  const [closing, setClosing] = useState<'cancel' | 'waive' | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  // G7: delete-settlement confirmation via Sheet.
  const [pendingDelete, setPendingDelete] =
    useState<ReimbursementSettlement | null>(null)

  const load = () => {
    setError('')
    getReimbursementClaim(initData, claimId)
      .then(setClaim)
      .catch((e) => {
        const m = errText(e)
        setError(m)
        toast.error(`Gagal memuat detail klaim: ${m}. Tap Retry.`)
      })
  }
  useEffect(load, [initData, claimId]) // eslint-disable-line

  async function doClose() {
    if (!claim || !closing) return
    if (!reason.trim()) {
      toast.error('Isi alasan dulu — alasan wajib untuk '
        + (closing === 'cancel' ? 'membatalkan' : 'mengikhlaskan')
        + ' sisa klaim. Belum ada yang berubah.')
      return
    }
    setBusy(true)
    try {
      const r = await closeReimbursementClaim(
        initData, claim.id, closing, reason.trim())
      toast.success(closing === 'cancel'
        ? `Klaim dibatalkan untuk sisa ${idrRaw(r.closed_remainder_amount ?? claim.outstanding_amount)}. Expense sisa dibalik; audit tetap ada.`
        : `Sisa klaim ${idrRaw(r.closed_remainder_amount ?? claim.outstanding_amount)} diikhlaskan. Expense sisa dibalik; audit tetap ada.`)
      setClosing(null); setReason('')
      setClaim(r)
      onChanged()
    } catch (e) {
      toast.error(`Gagal ${closing === 'cancel' ? 'membatalkan' : 'mengikhlaskan'} klaim: ${errText(e)}. Input alasan tetap ada — perbaiki lalu coba lagi.`)
    } finally { setBusy(false) }
  }

  async function doDeleteSettlement(s: ReimbursementSettlement) {
    setBusy(true)
    try {
      const r = await deleteReimbursementSettlement(initData, s.id)
      toast.success(
        `Pembayaran ${idrRaw(s.amount_paid)} dihapus — kedua leg `
        + `(Repay ${idrRaw(s.repay_amount)}`
        + (s.gift_amount > 0
          ? ` + Hadiah ${idrRaw(s.gift_amount)}` : '')
        + `) dibalik. Sisa klaim ${idrRaw(r.outstanding_after)}.`
        + (r.source_balance_after !== null
          ? ` Saldo ${s.source_account_name ?? 'akun sumber'} ${idrRaw(r.source_balance_after)}.`
          : '')
        + ` Total liquid ${idrRaw(r.liquid_total_after)}.`)
      setClaim(r.claim)
      onChanged()
    } catch (e) {
      toast.error(`Gagal menghapus pembayaran: ${errText(e)}. Tidak ada yang berubah.`)
    } finally { setBusy(false) }
  }

  if (error) return (
    <Card>
      <button type="button" className="pl-btn pl-btn-secondary pl-reimb-back"
        onClick={onBack}>‹ Daftar klaim</button>
      <div className="pl-state pl-state-error" role="alert">
        <p>{error}</p>
          <button type="button" className="pl-btn pl-btn-secondary"
          onClick={load}>↻ Retry</button>
      </div>
    </Card>
  )
  if (!claim) return (
    <Card>
      <p className="pl-muted" role="status" aria-busy="true">
        Memuat klaim…</p>
    </Card>
  )

  const settlements = claim.settlements ?? []
  const canPay = claim.outstanding_amount > 0
  const canClose = claim.outstanding_amount > 0
  const mutable = claim.waived_amount === 0
    && claim.cancelled_amount === 0

  return (
    <Card>
      <button type="button" className="pl-btn pl-btn-secondary pl-reimb-back"
        onClick={onBack}>‹ Daftar klaim</button>
      <h2>🧾 {claim.description || claim.category_name || 'Klaim reimburse'}</h2>
      <p className="pl-muted pl-hint">
        {claim.category_name ?? '—'} · transaksi{' '}
        {fmtDate(claim.purchase_date)}
        {claim.created_at
          ? ` · dicatat ${fmtDate(claim.created_at.slice(0, 10))}`
          : ''}
        {' '}· via istri{' '}
        <span className={claimStatusClass(claim.status)}>
          {claimStatusLabel(claim)}</span>
      </p>
      <div className="pl-row"><span>Nominal klaim</span>
        <strong>{idr(claim.amount)}</strong></div>
      <div className="pl-row"><span>Sudah dibayar (repay)</span>
        <strong>{idr(claim.settled_amount)}</strong></div>
      {claim.waived_amount > 0 && (
        <div className="pl-row"><span>Diikhlaskan</span>
          <strong>{idr(claim.waived_amount)}</strong></div>)}
      {claim.cancelled_amount > 0 && (
        <div className="pl-row"><span>Dibatalkan</span>
          <strong>{idr(claim.cancelled_amount)}</strong></div>)}
      <div className="pl-row"><span>Sisa utang reimburse</span>
        <strong className={claim.outstanding_amount > 0
          ? 'pl-neg' : 'pl-pos'}>
          {idr(claim.outstanding_amount)}</strong></div>
      {(claim.cancel_reason || claim.waive_reason) && (
        <p className="pl-muted pl-hint">
          Alasan: {claim.cancel_reason || claim.waive_reason}</p>)}

      {canPay && !paying && !editing && (
        <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
          onClick={() => setPaying(true)}>
          💸 Bayar istri — sisa {idr(claim.outstanding_amount)}
        </button>)}
      {paying && (
        <PaySheet initData={initData} claim={claim} sources={sources}
          liquidTotal={liquidTotal}
          onCancel={() => setPaying(false)}
          onDone={(updated) => {
            setPaying(false); setClaim(updated); onChanged()
          }} />)}
      {editing && (
        <PaySheet initData={initData} claim={claim} sources={sources}
          liquidTotal={liquidTotal} editing={editing}
          onCancel={() => setEditing(null)}
          onDone={(updated) => {
            setEditing(null); setClaim(updated); onChanged()
          }} />)}

      <h3>🕘 Timeline pembayaran</h3>
      {settlements.length === 0 && (
        <p className="pl-muted pl-hint">Belum ada pembayaran.</p>)}
      {settlements.map((s) => (
        <div className="pl-reimb-settlement" key={s.id}>
          <div className="pl-row">
            <span>{fmtDate(s.paid_date)} — bayar dari{' '}
              {s.source_account_name ?? `#${s.source_account_id}`}
              {' '}({s.method === 'cash' ? 'tunai' : 'transfer'})
              {s.note ? <><br /><small className="pl-muted">
                {s.note}</small></> : null}
            </span>
            <strong>{idr(s.amount_paid)}</strong>
          </div>
          <div className="pl-row">
            <span className="pl-muted">
              ↩️ Repay reimburse istri (bukan expense)</span>
            <span>{idr(s.repay_amount)}</span>
          </div>
          {s.gift_amount > 0 && (
            <div className="pl-row">
              <span className="pl-muted">
                🎁 Hadiah / uang saku istri (expense)</span>
              <span className="pl-reimb-gift">{idr(s.gift_amount)}</span>
            </div>)}
          {mutable && !paying && !editing && (
            <div className="pl-reimb-actions">
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy} onClick={() => setEditing(s)}>
                ✏️ Edit pembayaran</button>
              <button type="button" className="pl-btn pl-btn-secondary pl-danger"
                disabled={busy} onClick={() => setPendingDelete(s)}>
                🗑️ Hapus pembayaran</button>
            </div>)}
        </div>
      ))}

      {canClose && !paying && !editing && (
        <div className="pl-reimb-close">
          {!closing ? (
            <div className="pl-reimb-actions">
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy} onClick={() => setClosing('cancel')}>
                🚫 Batalkan sisa klaim</button>
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy} onClick={() => setClosing('waive')}>
                🤲 Istri ikhlaskan sisa</button>
            </div>
          ) : (
            <div className="pl-form">
              <p className="pl-warn">
                {closing === 'cancel'
                  ? `Batalkan sisa ${idrRaw(claim.outstanding_amount)}? Expense sisa dibalik dari ceiling; bagian yang sudah dibayar tidak berubah.`
                  : `Ikhlaskan sisa ${idrRaw(claim.outstanding_amount)}? Expense sisa dibalik dari ceiling; bagian yang sudah dibayar tidak berubah.`}
              </p>
              <label>Alasan (wajib)
                <input value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder={closing === 'cancel'
                    ? 'mis. salah catat / barang diretur'
                    : 'mis. istri bilang tidak usah diganti'} />
              </label>
              <button type="button" className="pl-btn pl-btn-primary pl-btn-full" disabled={busy}
                onClick={doClose}>
                {busy ? 'Menyimpan…'
                  : closing === 'cancel'
                    ? '✅ Confirm batalkan sisa'
                    : '✅ Confirm ikhlaskan sisa'}
              </button>
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy}
                onClick={() => { setClosing(null); setReason('') }}>
                ✖️ Kembali (tidak ada perubahan)</button>
            </div>
          )}
        </div>
      )}
      <Sheet open={pendingDelete !== null} danger
        title={pendingDelete
          ? `Hapus pembayaran ${idrRaw(pendingDelete.amount_paid)} (${fmtDate(pendingDelete.paid_date)})?`
          : ''}
        description={pendingDelete
          ? `Kedua leg dibalik atomik: Repay ${idrRaw(pendingDelete.repay_amount)}`
            + (pendingDelete.gift_amount > 0
              ? ` + Hadiah ${idrRaw(pendingDelete.gift_amount)}` : '')
            + ` kembali ke ${pendingDelete.source_account_name ?? 'akun sumber'}, `
            + 'klaim terbuka lagi sebesar repay-nya.'
          : undefined}
        confirmLabel="🗑️ Hapus" cancelLabel="Simpan"
        onCancel={() => setPendingDelete(null)}
        onConfirm={() => {
          const target = pendingDelete
          setPendingDelete(null)
          if (target) void doDeleteSettlement(target)
        }} />
    </Card>
  )
}

function PaySheet({ initData, claim, sources, liquidTotal, editing,
  onCancel, onDone }: {
  initData: string
  claim: ReimbursementClaim
  sources: SourceAccount[]
  liquidTotal: number
  editing?: ReimbursementSettlement
  onCancel: () => void
  onDone: (claim: ReimbursementClaim) => void
}) {
  const toast = useToast()
  // Editing: outstanding before this settlement = current remainder
  // + this settlement's repay leg (backend recomputes the same way).
  const outstanding = editing
    ? claim.outstanding_amount + editing.repay_amount
    : claim.outstanding_amount
  const [amount, setAmount] = useState(
    String(editing ? editing.amount_paid : outstanding))
  const [sourceId, setSourceId] = useState(
    editing?.source_account_id ?? sources[0]?.account_id ?? 0)
  const [date, setDate] = useState(editing?.paid_date ?? todayIso())
  const [method, setMethod] = useState<'transfer' | 'cash'>(
    editing?.method === 'cash' ? 'cash' : 'transfer')
  const [note, setNote] = useState(editing?.note ?? '')
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const keyRef = useRef(newKey())

  const amt = Number(amount.replace(/\D/g, '')) || 0
  const split = splitPayment(amt, outstanding)
  const source = sources.find((s) => s.account_id === sourceId)
  // Preview only; server response is truth after Confirm. Editing
  // first reverses the old payment, so add it back when the source
  // account is unchanged.
  const reversal = editing && editing.source_account_id === sourceId
    ? editing.amount_paid : 0
  const sourceAfter = source
    ? source.balance + (source.isLiability
        ? amt - reversal : reversal - amt)
    : 0
  const liquidAfter = liquidTotal
    + (source && !source.isLiability ? reversal - amt : 0)
    + (editing && editing.source_account_id !== sourceId
        && sources.find((s) => s.account_id
            === editing.source_account_id
            && !s.isLiability)
        ? editing.amount_paid : 0)

  function validate(): string {
    if (split.kind === 'invalid')
      return 'Isi nominal bayar di atas Rp0 dulu. Belum ada yang tersimpan.'
    if (!source)
      return 'Pilih akun sumber dulu. Belum ada yang tersimpan.'
    if (!date) return 'Pilih tanggal bayar dulu. Belum ada yang tersimpan.'
    return ''
  }

  async function submit() {
    const err = validate()
    if (err) { toast.error(err); return }
    setBusy(true)
    try {
      const result = editing
        ? await updateReimbursementSettlement(initData, editing.id, {
            amount_paid: amt, source_account_id: sourceId,
            paid_date: date, method, note: note.trim() || null,
          })
        : await settleReimbursementClaim(initData, claim.id, {
            amount_paid: amt, source_account_id: sourceId,
            paid_date: date, method, note: note.trim() || null,
            excess_as: 'gift', idempotency_key: keyRef.current,
          })
      toast.success(settlementSuccessMessage(
        result, source?.name ?? 'akun sumber'))
      keyRef.current = newKey()
      onDone(result.claim)
    } catch (e) {
      toast.error(
        `Gagal bayar istri ${idrRaw(amt)}: ${errText(e)}. `
        + 'Belum ada yang tersimpan — input tetap ada, perbaiki lalu '
        + 'Confirm lagi.')
    } finally { setBusy(false) }
  }

  if (confirming) {
    return (
      <div className="pl-confirm" role="dialog"
        aria-label="Konfirmasi bayar istri">
        <h3>✅ Konfirmasi {editing ? 'edit pembayaran' : 'bayar istri'}</h3>
        <div className="pl-row">
          <span>Bayar istri dari {source?.name ?? '—'}</span>
          <strong>{idrRaw(amt)}</strong>
        </div>
        <div className="pl-row">
          <span>↩️ Repay klaim (bukan expense)
            {split.remainingAfter === 0
              ? ' → Lunas, sisa klaim Rp0'
              : ` → sisa klaim ${idrRaw(split.remainingAfter)}`}</span>
          <strong>{idrRaw(split.repay)}</strong>
        </div>
        {split.gift > 0 && (<>
          <div className="pl-row">
            <span>🎁 Hadiah / uang saku istri (expense hadiah)</span>
            <strong className="pl-reimb-gift">
              {idrRaw(split.gift)}</strong>
          </div>
          <p className="pl-muted pl-hint">
            Kelebihan sebagai: Hadiah (default). Ceiling hadiah
            tersisa / belum diset ditampilkan setelah tersimpan;
            kategori Hadiah / uang saku istri dibuat otomatis
            bila belum ada.</p>
        </>)}
        <p className="pl-muted pl-hint">
          Expense belanja tidak bertambah; hadiah tercatat expense
          hadiah.</p>
        <div className="pl-row">
          <span>Saldo {source?.name ?? 'akun sumber'} setelah
            {source?.isLiability ? ' (utang CC bertambah)' : ''}</span>
          <strong>{idr(sourceAfter)}</strong>
        </div>
        <div className="pl-row">
          <span>Total liquid setelah</span>
          <strong>{idr(liquidAfter)}</strong>
        </div>
        <button type="button" className="pl-btn pl-btn-primary pl-btn-full" disabled={busy}
          onClick={submit}>
          {busy ? 'Menyimpan…'
            : `✅ Confirm bayar ${idrRaw(amt)}`}
        </button>
        <button type="button" className="pl-btn pl-btn-secondary" disabled={busy}
          onClick={() => setConfirming(false)}>
          ✖️ Kembali — input tetap ada, belum tersimpan
        </button>
      </div>
    )
  }

  return (
    <div className="pl-form pl-reimb-pay">
      <h3>{editing ? '✏️ Edit pembayaran' : '💸 Bayar istri'}</h3>
      <div className="pl-reimb-owing">
        <span className="pl-muted">
          Klaim {claim.category_name ?? ''} · {fmtDate(claim.purchase_date)}
        </span>
        <strong>Sisa utang {idr(outstanding)}</strong>
      </div>
      <label>Nominal bayar (Rp)
        {amt > 0 && <span className="pl-amt-preview">{idrRaw(amt)}</span>}
        <input inputMode="numeric" value={amount}
          onChange={(e) => setAmount(
            e.target.value.replace(/\D/g, '').slice(0, 12))}
          placeholder={String(outstanding)} />
      </label>
      <label>Dari akun
        <select value={sourceId}
          onChange={(e) => setSourceId(Number(e.target.value))}>
          {sources.map((s) => (
            <option key={s.account_id} value={s.account_id}>
              {s.name} · {s.isLiability ? 'utang' : 'saldo'} {idr(s.balance)}
            </option>
          ))}
        </select>
      </label>
      <label>Tanggal bayar
        <input type="date" value={date} max={todayIso()}
          min={(() => { const d = new Date()
            d.setMonth(d.getMonth() - 2)
            return d.toISOString().slice(0, 10) })()}
          onChange={(e) => setDate(e.target.value)} />
      </label>
      <label>Metode
        <select value={method}
          onChange={(e) => setMethod(
            e.target.value === 'cash' ? 'cash' : 'transfer')}>
          <option value="transfer">Transfer</option>
          <option value="cash">Tunai</option>
        </select>
      </label>
      <label>Catatan
        <input value={note} onChange={(e) => setNote(e.target.value)}
          placeholder="Catatan (opsional)" />
      </label>
      <div className="pl-impact" aria-live="polite">
        <h3>Rincian otomatis</h3>
        <div className="pl-row"><span>Repay klaim</span>
          <strong>{idrRaw(split.repay)}</strong></div>
        {split.gift > 0 && (
          <div className="pl-row">
            <span>Hadiah / uang saku</span>
            <strong className="pl-reimb-gift">
              {idrRaw(split.gift)}</strong>
          </div>)}
        <div className="pl-row"><span>Sisa klaim setelah</span>
          <strong>{idrRaw(split.remainingAfter)}
            {split.kind === 'exact' || split.kind === 'overpay'
              ? ' · Lunas' : ''}</strong></div>
        {split.gift > 0 && (
          <p className="pl-muted pl-hint">
            Kelebihan sebagai: <strong>Hadiah (default)</strong></p>)}
        <p className="pl-muted pl-hint">
          Expense belanja tidak bertambah; hadiah tercatat expense
          hadiah.</p>
      </div>
      <button type="button" className="pl-btn pl-btn-primary pl-btn-full" disabled={busy}
        onClick={() => {
          const err = validate()
          if (err) { toast.error(err); return }
          setConfirming(true)
        }}>
        Lanjut konfirmasi
      </button>
      <button type="button" className="pl-btn pl-btn-secondary" disabled={busy}
        onClick={onCancel}>
        ✖️ Batal — belum ada yang tersimpan
      </button>
    </div>
  )
}
