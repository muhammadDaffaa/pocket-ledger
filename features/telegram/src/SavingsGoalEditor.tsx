import { useState } from 'react'
import { updateSavingsGoal, type MiniAppSummary } from './api'
import { idrRaw } from './privacy'
import { useToast } from './toast'

type Goal = MiniAppSummary['goals'][number]
type Account = MiniAppSummary['position']['asset_accounts'][number]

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
  const [accountId, setAccountId] = useState(goal.account_id ?? 0)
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
    const linkedName = accounts.find((a) => a.account_id === accountId)?.name
    setBusy(true)
    try {
      const r = await updateSavingsGoal(initData, goal.id, {
        name: name.trim(), account_id: accountId || null,
        target_amount: targetAmount, target_date: date || null,
      })
      toast.success(r.unlinked
        ? `Savings goal ${r.name} unlinked from ${r.previous_account_name ?? 'its account'}. Account balance and reserved status unchanged.`
        : `Savings goal ${r.name} saved: target ${idrRaw(targetAmount)}${linkedName ? ` linked to ${linkedName}` : ' with no linked account'}${date ? ` by ${date}` : ''}. Balances unchanged.`)
      onClose(); onDone()
    } catch (e) {
      toast.error(`Failed to edit savings goal ${name}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy(false) }
  }

  return (
    <div className="tma-sheet-backdrop" onClick={() => !busy && onClose()}>
      <div className="tma-sheet" role="dialog" aria-modal="true"
        aria-label={`Edit savings goal ${goal.name}`}
        onClick={(e) => e.stopPropagation()}>
        <div className="tma-sheet-head">
          <strong>✏️ Edit savings goal</strong>
          <button type="button" className="tma-del" aria-label="Close"
            onClick={onClose}>✕</button>
        </div>
        <label>Goal name
          <input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>Linked account
          <select aria-label="Linked account" value={accountId}
            onChange={(e) => setAccountId(Number(e.target.value))}>
            <option value={0}>— No linked account (unlink) —</option>
            {activeAccounts.map((a) => (
              <option key={a.account_id} value={a.account_id}>{a.name}</option>))}
            {accountId !== 0 &&
              !activeAccounts.some((a) => a.account_id === accountId) && (
              <option value={accountId}>Current linked account</option>)}
          </select></label>
        <label>Target amount (Rp)
          <input inputMode="numeric" value={target}
            onChange={(e) => setTarget(e.target.value.replace(/\D/g, ''))} /></label>
        <label>Target date (optional)
          <input type="date" value={date}
            onChange={(e) => setDate(e.target.value)} /></label>
        <p className="tma-muted tma-hint">Unlink/relink does not move money. Account balance and 🔒 reserved status stay unchanged.</p>
        <button type="button" className="tma-submit"
          disabled={busy} onClick={save}>
          {busy ? 'Saving…' : 'Save savings goal'}</button>
        <button type="button" className="tma-sheet-cancel"
          disabled={busy} onClick={onClose}>Cancel</button>
      </div>
    </div>
  )
}
