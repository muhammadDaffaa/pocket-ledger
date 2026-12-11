import { useState } from 'react'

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

export default function Settings({ initData, onDone }: { initData: string; onDone: () => void }) {
  const [catName, setCatName] = useState('')
  const [catType, setCatType] = useState('EXPENSE')
  const [accName, setAccName] = useState('')
  const [accSubtype, setAccSubtype] = useState('CASH')
  const [accBalance, setAccBalance] = useState('0')
  const [msg, setMsg] = useState('')

  async function addCategory() {
    try {
      await post(initData, '/api/miniapp/categories', { name: catName, tx_type: catType })
      setMsg(`✅ Category ${catName} ditambah`); setCatName(''); onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal') }
  }
  async function addAccount() {
    try {
      await post(initData, '/api/miniapp/accounts', {
        name: accName, subtype: accSubtype,
        opening_balance: Number(accBalance.replace(/\D/g, '')) || 0,
      })
      setMsg(`✅ Account ${accName} ditambah`); setAccName(''); onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal') }
  }

  return (
    <div className="tma-form">
      <h2>⚙️ Settings</h2>
      <label>New category
        <input value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Transport" /></label>
      <label>Type
        <select value={catType} onChange={(e) => setCatType(e.target.value)}>
          <option value="EXPENSE">🔴 Expense</option><option value="INCOME">🟢 Income</option>
        </select></label>
      <button className="tma-submit" onClick={addCategory}>➕ Add Category</button>
      <label>New account
        <input value={accName} onChange={(e) => setAccName(e.target.value)} placeholder="BCA" /></label>
      <label>Subtype
        <select value={accSubtype} onChange={(e) => setAccSubtype(e.target.value)}>
          <option>CASH</option><option>CHECKING</option><option>SAVINGS</option><option>EWALLET</option>
        </select></label>
      <label>Opening balance (Rp)
        <input inputMode="numeric" value={accBalance} onChange={(e) => setAccBalance(e.target.value.replace(/\D/g, ''))} placeholder="0" /></label>
      <button className="tma-submit" onClick={addAccount}>➕ Add Account</button>
      {msg && <p className="tma-muted">{msg}</p>}
    </div>
  )
}
