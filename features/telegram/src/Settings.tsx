import { useEffect, useState } from 'react'
import { createSavingsGoal, getFormData, type FormData, type MiniAppSummary } from './api'

async function post(initData: string, path: string, body: unknown) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const d = await r.json().catch(() => ({})) as { detail?: string }
    throw new Error((d.detail === 'Request validation failed' ? 'Cek lagi isian lu bro — nama wajib diisi, nominal harus angka.' : d.detail) ?? `Failed: ${r.status}`)
  }
  return r.json()
}

export default function Settings({ initData, accounts, onDone }: {
  initData: string
  accounts: MiniAppSummary['position']['asset_accounts']
  onDone: () => void
}) {
  const [catName, setCatName] = useState('')
  const [catType, setCatType] = useState('EXPENSE')
  const [catParent, setCatParent] = useState(0)
  const [allCats, setAllCats] = useState<FormData['categories']>([])
  const [catRefresh, setCatRefresh] = useState(0)
  useEffect(() => {
    getFormData(initData).then((d) => setAllCats(d.categories)).catch(() => {})
  }, [initData, catRefresh])
  const expenseParents = allCats.filter(
    (c) => c.tx_type === 'EXPENSE' && !c.parent_category_id && c.active !== false)
  const [accName, setAccName] = useState('')
  const [accKind, setAccKind] = useState('ASSET')
  const [accSubtype, setAccSubtype] = useState('CASH')
  const [accBalance, setAccBalance] = useState('0')
  const [goalName, setGoalName] = useState('')
  const [goalAccount, setGoalAccount] = useState(accounts[0]?.account_id ?? 0)
  const [goalTarget, setGoalTarget] = useState('')
  const [goalDate, setGoalDate] = useState('')
  const [msg, setMsg] = useState('')

  async function addCategory() {
    try {
      await post(initData, '/api/miniapp/categories', {
        name: catName, tx_type: catType,
        parent_category_id: catType === 'EXPENSE' && catParent ? catParent : null,
      })
      setMsg(`✅ Category ${catName} ditambah`); setCatName(''); setCatParent(0); setCatRefresh((n) => n + 1); onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal') }
  }
  async function addAccount() {
    try {
      await post(initData, '/api/miniapp/accounts', {
        name: accName, kind: accKind, subtype: accSubtype,
        opening_balance: Number(accBalance.replace(/\D/g, '')) || 0,
      })
      setMsg(`✅ Account ${accName} ditambah`); setAccName(''); onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal') }
  }
  async function addGoal() {
    const target = Number(goalTarget.replace(/\D/g, '')) || 0
    if (!goalName.trim()) { setMsg('Isi nama goal dulu bro'); return }
    if (!goalAccount) { setMsg('Pilih account buat goal-nya bro'); return }
    if (!target) { setMsg('Isi target amount dulu bro'); return }
    try {
      await createSavingsGoal(initData, {
        name: goalName.trim(), account_id: goalAccount,
        target_amount: target, target_date: goalDate || null,
      })
      setMsg(`🎯 Goal ${goalName.trim()} ditambah`); setGoalName(''); setGoalTarget(''); setGoalDate(''); onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal') }
  }

  return (
    <div className="tma-form tma-card">
      <h2>⚙️ Settings</h2>
      <label>New category
        <input value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Transport" /></label>
      <label>Type
        <select value={catType} onChange={(e) => { setCatType(e.target.value); setCatParent(0) }}>
          <option value="EXPENSE">🔴 Expense</option><option value="INCOME">🟢 Income</option>
        </select></label>
      {catType === 'EXPENSE' && (
        <label>Parent category (optional, buat subcategory)
          <select value={catParent} onChange={(e) => setCatParent(Number(e.target.value))}>
            <option value={0}>— kategori utama —</option>
            {expenseParents.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select></label>)}
      <button className="tma-submit" onClick={addCategory}>➕ Add Category</button>
      <label>New account
        <input value={accName} onChange={(e) => setAccName(e.target.value)} placeholder={accKind === 'LIABILITY' ? 'Kartu kredit BCA' : 'BCA'} /></label>
      <label>Kind
        <select value={accKind} onChange={(e) => {
          setAccKind(e.target.value)
          setAccSubtype(e.target.value === 'LIABILITY' ? 'CREDIT_CARD' : 'CASH')
        }}>
          <option value="ASSET">🏦 Asset (uang lu)</option>
          <option value="LIABILITY">💳 Liability (utang lu)</option>
        </select></label>
      <label>Subtype
        <select value={accSubtype} onChange={(e) => setAccSubtype(e.target.value)}>
          {accKind === 'LIABILITY' ? (<>
            <option value="CREDIT_CARD">Credit Card</option>
            <option value="PERSONAL_DEBT">Personal Debt</option>
            <option value="PAYLATER">Paylater</option>
            <option value="LOAN">Loan</option>
          </>) : (<>
            <option>CASH</option><option>CHECKING</option><option>SAVINGS</option><option>EWALLET</option>
          </>)}
        </select></label>
      <label>{accKind === 'LIABILITY' ? 'Amount owed (Rp)' : 'Opening balance (Rp)'}
        <input inputMode="numeric" value={accBalance} onChange={(e) => setAccBalance(e.target.value.replace(/\D/g, ''))} placeholder="0" /></label>
      <button className="tma-submit" onClick={addAccount}>➕ Add Account</button>

      <h3>🎯 New savings goal</h3>
      <p className="tma-muted tma-hint">Account yang dipilih jadi reserved buat goal ini, jadi saldo available berkurang sebesar saldo account itu bro.</p>
      <label>Goal name
        <input value={goalName} onChange={(e) => setGoalName(e.target.value)} placeholder="Dana darurat" /></label>
      <label>Linked account
        <select value={goalAccount} onChange={(e) => setGoalAccount(Number(e.target.value))}>
          {accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.name}</option>)}
        </select></label>
      <label>Target amount (Rp)
        <input inputMode="numeric" value={goalTarget} onChange={(e) => setGoalTarget(e.target.value.replace(/\D/g, ''))} placeholder="10000000" /></label>
      <label>Target date (optional)
        <input type="date" value={goalDate} onChange={(e) => setGoalDate(e.target.value)} /></label>
      <button className="tma-submit" onClick={addGoal}>🎯 Add Savings Goal</button>
      {msg && <p className="tma-muted">{msg}</p>}
    </div>
  )
}
