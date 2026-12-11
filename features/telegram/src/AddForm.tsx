import { useEffect, useRef, useState } from 'react'
import { createTransaction, getFormData, type FormData, type MiniAppSummary } from './api'

export type EditInitial = {
  type: 'EXPENSE' | 'INCOME' | 'TRANSFER'; amount: number
  accountId: number; toAccountId?: number; categoryId?: number
  description?: string; date?: string
}
export default function AddForm({ initData, accounts, onDone, initial, onSaved }: {
  initData: string
  accounts: MiniAppSummary['position']['asset_accounts']
  onDone: () => void
  initial?: EditInitial
  onSaved?: (newId: number) => Promise<void>
}) {
  const [form, setForm] = useState<FormData | null>(null)
  const [type, setType] = useState<'EXPENSE' | 'INCOME' | 'TRANSFER'>(initial?.type ?? 'EXPENSE')
  const [amount, setAmount] = useState(initial ? String(initial.amount) : '')
  const [account, setAccount] = useState(initial?.accountId ?? accounts[0]?.account_id ?? 0)
  const [toAccount, setToAccount] = useState(initial?.toAccountId ?? accounts[1]?.account_id ?? 0)
  const [category, setCategory] = useState(initial?.categoryId ?? 0)
  const [desc, setDesc] = useState(initial?.description ?? '')
  const [date, setDate] = useState(initial?.date ?? new Date().toISOString().slice(0, 10))
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const keyRef = useRef(crypto.randomUUID().replaceAll('-', ''))

  useEffect(() => { getFormData(initData).then(setForm).catch((e) => setMsg(String(e))) }, [initData])
  const cats = (form?.categories ?? []).filter((c) => c.tx_type === type)
  useEffect(() => { if (cats.length && !cats.some((c) => c.id === category)) setCategory(cats[0].id) }, [type, form]) // eslint-disable-line

  async function submit() {
    const amt = Number(amount.replace(/\D/g, ''))
    if (!amt) { setMsg('Isi amount dulu bro'); return }
    setBusy(true); setMsg('')
    try {
      const r = await createTransaction(initData, {
        tx_type: type, amount: amt, account_id: account,
        to_account_id: type === 'TRANSFER' ? toAccount : null,
        category_id: type === 'TRANSFER' ? null : category,
        description: desc || null, tx_date: date,
        idempotency_key: keyRef.current,
      })
      if (onSaved) await onSaved(r.id)
      setMsg(`✅ Tersimpan #${r.id}`)
      keyRef.current = crypto.randomUUID().replaceAll('-', '')
      setAmount(''); setDesc('')
      onDone()
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Gagal menyimpan')
    } finally { setBusy(false) }
  }

  if (!form) return <div className="tma-state">{msg || 'Loading form…'}</div>
  if (!form.writes_enabled) return <div className="tma-state">Writes disabled</div>
  return (
    <div className="tma-form">
      <div className="tma-seg">
        {(['EXPENSE', 'INCOME', 'TRANSFER'] as const).map((t) => (
          <button key={t} className={type === t ? 'on' : ''} onClick={() => setType(t)}>
            {t === 'EXPENSE' ? '🔴 Expense' : t === 'INCOME' ? '🟢 Income' : '🔁 Transfer'}
          </button>
        ))}
      </div>
      <label>Amount (Rp)<input inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, ''))} placeholder="50000" /></label>
      <label>{type === 'TRANSFER' ? 'From account' : 'Account'}
        <select value={account} onChange={(e) => setAccount(Number(e.target.value))}>
          {accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.name}</option>)}
        </select></label>
      {type === 'TRANSFER' ? (
        <label>To account
          <select value={toAccount} onChange={(e) => setToAccount(Number(e.target.value))}>
            {accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.name}</option>)}
          </select></label>
      ) : (
        <label>Category
          <select value={category} onChange={(e) => setCategory(Number(e.target.value))}>
            {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select></label>
      )}
      <label>Date<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      <label>Description<input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="beli kopi" /></label>
      <button className="tma-submit" disabled={busy} onClick={submit}>{busy ? 'Saving…' : '💾 Save Transaction'}</button>
      {msg && <p className="tma-muted">{msg}</p>}
    </div>
  )
}
