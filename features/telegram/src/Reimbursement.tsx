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
      aria-label={`Wife reimbursement ${idr(amount)}, ${claimCount} claim${claimCount === 1 ? '' : 's'} — open claim list`}>
      <span>🧾 Wife reimbursement <strong>{idr(amount)}</strong>
        {' '}· {claimCount} claim{claimCount === 1 ? '' : 's'}</span>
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
        toast.error(`Failed to load reimbursement claims: ${m}. Tap Retry.`)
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
        onClick={onBack}>‹ Back</button>
      <h2>🧾 Wife reimbursement</h2>
      {error && (
        <div className="pl-state pl-state-error" role="alert">
          <p>{error}</p>
          <button type="button" className="pl-btn pl-btn-secondary"
            onClick={loadList}>↻ Retry</button>
        </div>)}
      {!error && claims === null && (
        <p className="pl-muted" role="status" aria-busy="true">
          Loading claims…</p>)}
      {claims !== null && (<>
        <div className="pl-row">
          <span>Unpaid</span>
          <strong>{idr(total)} · {count} claim{count === 1 ? '' : 's'}</strong>
        </div>
        {claims.length === 0 && (
          <p className="pl-muted pl-hint">
            📭 No claims yet. Add an expense with
            “Paid with: Wife's money (reimbursement)”.</p>)}
        {claims.map((c) => (
          <button type="button" key={c.id}
            className="pl-row pl-row-button pl-reimb-claim-row"
            onClick={() => setSelectedId(c.id)}
            aria-label={`Claim ${c.category_name ?? ''} ${idr(c.amount)}, ${claimStatusLabel(c)}, ${idr(c.outstanding_amount)} remaining`}>
            <span>
              {c.description || c.category_name || 'Reimbursement claim'}
              <br />
              <small className="pl-muted">
                {c.category_name ?? '—'} · {fmtDate(c.purchase_date)}
                {' '}· via wife</small>
              <br />
              <span className={claimStatusClass(c.status)}>
                {claimStatusLabel(c)}</span>
            </span>
            <span className="pl-reimb-claim-amt">
              <strong>{idr(c.amount)}</strong>
              {c.outstanding_amount > 0 && (
                <><br /><small className="pl-muted">
                  {idr(c.outstanding_amount)} remaining</small></>)}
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
        toast.error(`Failed to load claim details: ${m}. Tap Retry.`)
      })
  }
  useEffect(load, [initData, claimId]) // eslint-disable-line

  async function doClose() {
    if (!claim || !closing) return
    if (!reason.trim()) {
      toast.error('Enter a reason first — a reason is required to '
        + (closing === 'cancel' ? 'cancel' : 'waive')
        + ' the remaining claim. Nothing has changed yet.')
      return
    }
    setBusy(true)
    try {
      const r = await closeReimbursementClaim(
        initData, claim.id, closing, reason.trim())
      toast.success(closing === 'cancel'
        ? `Claim cancelled for the remaining ${idrRaw(r.closed_remainder_amount ?? claim.outstanding_amount)}. The remaining expense was reversed; the audit trail remains.`
        : `Remaining claim of ${idrRaw(r.closed_remainder_amount ?? claim.outstanding_amount)} waived. The remaining expense was reversed; the audit trail remains.`)
      setClosing(null); setReason('')
      setClaim(r)
      onChanged()
    } catch (e) {
      toast.error(`Failed to ${closing === 'cancel' ? 'cancel' : 'waive'} the claim: ${errText(e)}. Your reason input is kept — fix it and try again.`)
    } finally { setBusy(false) }
  }

  async function doDeleteSettlement(s: ReimbursementSettlement) {
    setBusy(true)
    try {
      const r = await deleteReimbursementSettlement(initData, s.id)
      toast.success(
        `Payment of ${idrRaw(s.amount_paid)} deleted — both legs `
        + `(Repay ${idrRaw(s.repay_amount)}`
        + (s.gift_amount > 0
          ? ` + Gift ${idrRaw(s.gift_amount)}` : '')
        + `) were reversed. Claim remaining ${idrRaw(r.outstanding_after)}.`
        + (r.source_balance_after !== null
          ? ` ${s.source_account_name ?? 'Source account'} balance ${idrRaw(r.source_balance_after)}.`
          : '')
        + ` Total liquid ${idrRaw(r.liquid_total_after)}.`)
      setClaim(r.claim)
      onChanged()
    } catch (e) {
      toast.error(`Failed to delete the payment: ${errText(e)}. Nothing has changed.`)
    } finally { setBusy(false) }
  }

  if (error) return (
    <Card>
      <button type="button" className="pl-btn pl-btn-secondary pl-reimb-back"
        onClick={onBack}>‹ Claim list</button>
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
        Loading claim…</p>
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
        onClick={onBack}>‹ Claim list</button>
      <h2>🧾 {claim.description || claim.category_name || 'Reimbursement claim'}</h2>
      <p className="pl-muted pl-hint">
        {claim.category_name ?? '—'} · transaction{' '}
        {fmtDate(claim.purchase_date)}
        {claim.created_at
          ? ` · recorded ${fmtDate(claim.created_at.slice(0, 10))}`
          : ''}
        {' '}· via wife{' '}
        <span className={claimStatusClass(claim.status)}>
          {claimStatusLabel(claim)}</span>
      </p>
      <div className="pl-row"><span>Claim amount</span>
        <strong>{idr(claim.amount)}</strong></div>
      <div className="pl-row"><span>Already repaid</span>
        <strong>{idr(claim.settled_amount)}</strong></div>
      {claim.waived_amount > 0 && (
        <div className="pl-row"><span>Waived</span>
          <strong>{idr(claim.waived_amount)}</strong></div>)}
      {claim.cancelled_amount > 0 && (
        <div className="pl-row"><span>Cancelled</span>
          <strong>{idr(claim.cancelled_amount)}</strong></div>)}
      <div className="pl-row"><span>Remaining reimbursement debt</span>
        <strong className={claim.outstanding_amount > 0
          ? 'pl-neg' : 'pl-pos'}>
          {idr(claim.outstanding_amount)}</strong></div>
      {(claim.cancel_reason || claim.waive_reason) && (
        <p className="pl-muted pl-hint">
          Reason: {claim.cancel_reason || claim.waive_reason}</p>)}

      {canPay && !paying && !editing && (
        <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
          onClick={() => setPaying(true)}>
          💸 Pay wife — {idr(claim.outstanding_amount)} remaining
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

      <h3>🕘 Payment timeline</h3>
      {settlements.length === 0 && (
        <p className="pl-muted pl-hint">No payments yet.</p>)}
      {settlements.map((s) => (
        <div className="pl-reimb-settlement" key={s.id}>
          <div className="pl-row">
            <span>{fmtDate(s.paid_date)} — paid from{' '}
              {s.source_account_name ?? `#${s.source_account_id}`}
              {' '}({s.method === 'cash' ? 'cash' : 'transfer'})
              {s.note ? <><br /><small className="pl-muted">
                {s.note}</small></> : null}
            </span>
            <strong>{idr(s.amount_paid)}</strong>
          </div>
          <div className="pl-row">
            <span className="pl-muted">
              ↩️ Wife reimbursement repay (not an expense)</span>
            <span>{idr(s.repay_amount)}</span>
          </div>
          {s.gift_amount > 0 && (
            <div className="pl-row">
              <span className="pl-muted">
                🎁 Gift / wife's allowance (expense)</span>
              <span className="pl-reimb-gift">{idr(s.gift_amount)}</span>
            </div>)}
          {mutable && !paying && !editing && (
            <div className="pl-reimb-actions">
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy} onClick={() => setEditing(s)}>
                ✏️ Edit payment</button>
              <button type="button" className="pl-btn pl-btn-secondary pl-danger"
                disabled={busy} onClick={() => setPendingDelete(s)}>
                🗑️ Delete payment</button>
            </div>)}
        </div>
      ))}

      {canClose && !paying && !editing && (
        <div className="pl-reimb-close">
          {!closing ? (
            <div className="pl-reimb-actions">
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy} onClick={() => setClosing('cancel')}>
                🚫 Cancel remaining claim</button>
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy} onClick={() => setClosing('waive')}>
                🤲 Wife waives the remainder</button>
            </div>
          ) : (
            <div className="pl-form">
              <p className="pl-warn">
                {closing === 'cancel'
                  ? `Cancel the remaining ${idrRaw(claim.outstanding_amount)}? The remaining expense is reversed from the ceiling; the part already paid does not change.`
                  : `Waive the remaining ${idrRaw(claim.outstanding_amount)}? The remaining expense is reversed from the ceiling; the part already paid does not change.`}
              </p>
              <label>Reason (required)
                <input value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder={closing === 'cancel'
                    ? 'e.g. recorded by mistake / item returned'
                    : 'e.g. wife said it does not need to be repaid'} />
              </label>
              <button type="button" className="pl-btn pl-btn-primary pl-btn-full" disabled={busy}
                onClick={doClose}>
                {busy ? 'Saving…'
                  : closing === 'cancel'
                    ? '✅ Confirm cancel remainder'
                    : '✅ Confirm waive remainder'}
              </button>
              <button type="button" className="pl-btn pl-btn-secondary"
                disabled={busy}
                onClick={() => { setClosing(null); setReason('') }}>
                ✖️ Back (no changes)</button>
            </div>
          )}
        </div>
      )}
      <Sheet open={pendingDelete !== null} danger
        title={pendingDelete
          ? `Delete payment of ${idrRaw(pendingDelete.amount_paid)} (${fmtDate(pendingDelete.paid_date)})?`
          : ''}
        description={pendingDelete
          ? `Both legs are reversed atomically: Repay ${idrRaw(pendingDelete.repay_amount)}`
            + (pendingDelete.gift_amount > 0
              ? ` + Gift ${idrRaw(pendingDelete.gift_amount)}` : '')
            + ` returns to ${pendingDelete.source_account_name ?? 'the source account'}, `
            + 'and the claim reopens by the repay amount.'
          : undefined}
        confirmLabel="🗑️ Delete" cancelLabel="Keep"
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
      return 'Enter a payment amount above Rp0 first. Nothing has been saved yet.'
    if (!source)
      return 'Pick a source account first. Nothing has been saved yet.'
    if (!date) return 'Pick a payment date first. Nothing has been saved yet.'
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
        result, source?.name ?? 'Source account'))
      keyRef.current = newKey()
      onDone(result.claim)
    } catch (e) {
      toast.error(
        `Failed to pay wife ${idrRaw(amt)}: ${errText(e)}. `
        + 'Nothing has been saved yet — your input is kept, fix it and tap '
        + 'Confirm again.')
    } finally { setBusy(false) }
  }

  if (confirming) {
    return (
      <div className="pl-confirm" role="dialog"
        aria-label="Confirm payment to wife">
        <h3>✅ Confirm {editing ? 'payment edit' : 'payment to wife'}</h3>
        <div className="pl-row">
          <span>Pay wife from {source?.name ?? '—'}</span>
          <strong>{idrRaw(amt)}</strong>
        </div>
        <div className="pl-row">
          <span>↩️ Claim repay (not an expense)
            {split.remainingAfter === 0
              ? ' → Paid in full, claim remaining Rp0'
              : ` → claim remaining ${idrRaw(split.remainingAfter)}`}</span>
          <strong>{idrRaw(split.repay)}</strong>
        </div>
        {split.gift > 0 && (<>
          <div className="pl-row">
            <span>🎁 Gift / wife's allowance (gift expense)</span>
            <strong className="pl-reimb-gift">
              {idrRaw(split.gift)}</strong>
          </div>
          <p className="pl-muted pl-hint">
            Excess as: Gift (default). The remaining gift ceiling /
            not-set state is shown after saving; the
            “Hadiah / uang saku istri” category is created
            automatically if it does not exist yet.</p>
        </>)}
        <p className="pl-muted pl-hint">
          Spending expense does not increase; the gift is recorded
          as a gift expense.</p>
        <div className="pl-row">
          <span>{source?.name ?? 'Source account'} balance after
            {source?.isLiability ? ' (CC debt increases)' : ''}</span>
          <strong>{idr(sourceAfter)}</strong>
        </div>
        <div className="pl-row">
          <span>Total liquid after</span>
          <strong>{idr(liquidAfter)}</strong>
        </div>
        <button type="button" className="pl-btn pl-btn-primary pl-btn-full" disabled={busy}
          onClick={submit}>
          {busy ? 'Saving…'
            : `✅ Confirm pay ${idrRaw(amt)}`}
        </button>
        <button type="button" className="pl-btn pl-btn-secondary" disabled={busy}
          onClick={() => setConfirming(false)}>
          ✖️ Back — input kept, not saved yet
        </button>
      </div>
    )
  }

  return (
    <div className="pl-form pl-reimb-pay">
      <h3>{editing ? '✏️ Edit payment' : '💸 Pay wife'}</h3>
      <div className="pl-reimb-owing">
        <span className="pl-muted">
          Claim {claim.category_name ?? ''} · {fmtDate(claim.purchase_date)}
        </span>
        <strong>Remaining debt {idr(outstanding)}</strong>
      </div>
      <label>Payment amount (Rp)
        {amt > 0 && <span className="pl-amt-preview">{idrRaw(amt)}</span>}
        <input inputMode="numeric" value={amount}
          onChange={(e) => setAmount(
            e.target.value.replace(/\D/g, '').slice(0, 12))}
          placeholder={String(outstanding)} />
      </label>
      <label>From account
        <select value={sourceId}
          onChange={(e) => setSourceId(Number(e.target.value))}>
          {sources.map((s) => (
            <option key={s.account_id} value={s.account_id}>
              {s.name} · {s.isLiability ? 'debt' : 'balance'} {idr(s.balance)}
            </option>
          ))}
        </select>
      </label>
      <label>Payment date
        <input type="date" value={date} max={todayIso()}
          min={(() => { const d = new Date()
            d.setMonth(d.getMonth() - 2)
            return d.toISOString().slice(0, 10) })()}
          onChange={(e) => setDate(e.target.value)} />
      </label>
      <label>Method
        <select value={method}
          onChange={(e) => setMethod(
            e.target.value === 'cash' ? 'cash' : 'transfer')}>
          <option value="transfer">Transfer</option>
          <option value="cash">Cash</option>
        </select>
      </label>
      <label>Note
        <input value={note} onChange={(e) => setNote(e.target.value)}
          placeholder="Note (optional)" />
      </label>
      <div className="pl-impact" aria-live="polite">
        <h3>Automatic breakdown</h3>
        <div className="pl-row"><span>Claim repay</span>
          <strong>{idrRaw(split.repay)}</strong></div>
        {split.gift > 0 && (
          <div className="pl-row">
            <span>Gift / allowance</span>
            <strong className="pl-reimb-gift">
              {idrRaw(split.gift)}</strong>
          </div>)}
        <div className="pl-row"><span>Claim remaining after</span>
          <strong>{idrRaw(split.remainingAfter)}
            {split.kind === 'exact' || split.kind === 'overpay'
              ? ' · Paid in full' : ''}</strong></div>
        {split.gift > 0 && (
          <p className="pl-muted pl-hint">
            Excess as: <strong>Gift (default)</strong></p>)}
        <p className="pl-muted pl-hint">
          Spending expense does not increase; the gift is recorded
          as a gift expense.</p>
      </div>
      <button type="button" className="pl-btn pl-btn-primary pl-btn-full" disabled={busy}
        onClick={() => {
          const err = validate()
          if (err) { toast.error(err); return }
          setConfirming(true)
        }}>
        Continue to confirmation
      </button>
      <button type="button" className="pl-btn pl-btn-secondary" disabled={busy}
        onClick={onCancel}>
        ✖️ Cancel — nothing saved yet
      </button>
    </div>
  )
}
