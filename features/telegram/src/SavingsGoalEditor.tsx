import { useState } from 'react'
import { updateSavingsGoal, type MiniAppSummary } from './api'
import { idrRaw, money } from './privacy'
import { useToast } from './toast'

type Goal = MiniAppSummary['goals'][number]
type Account = MiniAppSummary['position']['asset_accounts'][number]

/** Grouped IDR display for the target input; state stays raw digits. */
export function formatTargetInput(raw: string): string {
  const digits = raw.replace(/\D/g, '').replace(/^0+(?=\d)/, '')
  return digits ? `Rp${Number(digits).toLocaleString('id-ID')}` : ''
}

export default function SavingsGoalEditor({ initData, goal, accounts,
    onClose, onDone }: {
  initData: string
  goal: Goal
  accounts: Account[]
  onClose: () => void
  onDone: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [name, setName] = useState(goal.name)
  const [accountIds, setAccountIds] = useState<number[]>(
    goal.account_ids
      ?? (goal.linked_accounts?.map((a) => a.account_id)
        ?? (goal.account_id ? [goal.account_id] : [])))
  const [target, setTarget] = useState(String(goal.target_amount ?? ''))
  const [date, setDate] = useState(
    goal.target_date ? String(goal.target_date).slice(0, 10) : '')
  const activeAccounts = accounts.filter((a) => a.active !== false)

  async function save() {
    if (busy) return
    const targetAmount = Number(target.replace(/\D/g, '')) || 0
    if (!name.trim()) {
      toast.error('Failed: goal name is empty. Nothing was saved.'); return
    }
    if (!targetAmount) {
      toast.error('Failed: enter a target amount above Rp0. Nothing was saved.'); return
    }
    setBusy(true)
    try {
      const r = await updateSavingsGoal(initData, goal.id, {
        name: name.trim(), account_ids: accountIds,
        target_amount: targetAmount, target_date: date || null,
      })
      const removed = r.previous_account_names.filter(
        (n) => !r.account_names.includes(n))
      toast.success(r.unlinked
        ? `Savings goal ${r.name} unlinked from ${r.previous_account_name ?? 'its accounts'}. Account balances and reserved status unchanged.`
        : `Savings goal ${r.name} saved: target ${idrRaw(targetAmount)}${r.account_names.length ? ` linked to ${r.account_names.join(', ')}` : ' with no linked account'}${removed.length ? `; unlinked ${removed.join(', ')}` : ''}${date ? ` by ${date}` : ''}. Balances and reserved status unchanged.`)
      onClose(); onDone()
    } catch (e) {
      toast.error(`Failed to edit savings goal ${name}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy(false) }
  }

  return (
    <div className="pl-sheet-backdrop" onClick={() => !busy && onClose()}>
      <div className="pl-sheet" role="dialog" aria-modal="true"
        aria-label={`Edit savings goal ${goal.name}`}
        onClick={(e) => e.stopPropagation()}>
        <div className="pl-sheet-head">
          <strong>✏️ Edit savings goal</strong>
          <button type="button" className="pl-icon-btn" aria-label="Close"
            onClick={onClose}>✕</button>
        </div>
        <label>Goal name
          <input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <fieldset className="pl-linked-accounts">
          <legend>Linked accounts (full balance each)</legend>
          {activeAccounts.map((a) => (
            <label key={a.account_id} className="pl-check-row">
              <input type="checkbox"
                aria-label={`Link ${a.name} to ${goal.name}`}
                checked={accountIds.includes(a.account_id)}
                onChange={(e) => setAccountIds((ids) => e.target.checked
                  ? [...ids, a.account_id]
                  : ids.filter((id) => id !== a.account_id))} />
              <span className="pl-name">{a.name}
                <small className="pl-muted"> · {money(a.balance_as_of, a.currency)}{a.currency === 'USD' ? ' · USD' : ''}</small>
                {a.description && <small className="pl-muted pl-account-description">📍 {a.description}</small>}</span>
            </label>))}
          {activeAccounts.length === 0 &&
            <p className="pl-muted pl-hint">No active asset accounts.</p>}
        </fieldset>
        <label>Target amount
          <input inputMode="numeric" value={formatTargetInput(target)}
            placeholder="Rp0" aria-label="Target amount in rupiah"
            onChange={(e) => setTarget(e.target.value.replace(/\D/g, ''))} /></label>
        <label>Target date (optional)
          <input type="date" value={date}
            onChange={(e) => setDate(e.target.value)} /></label>
        <p className="pl-muted pl-hint">Uncheck all to unlink. Unlink/relink does not move money. Account balances and 🔒 reserved status stay unchanged.</p>
        <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
          disabled={busy} onClick={save}>
          {busy ? 'Saving…' : 'Save savings goal'}</button>
        <button type="button" className="pl-btn pl-btn-secondary pl-btn-full"
          disabled={busy} onClick={onClose}>Cancel</button>
      </div>
    </div>
  )
}
