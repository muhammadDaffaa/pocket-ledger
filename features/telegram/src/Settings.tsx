import { useEffect, useState } from 'react'
import { createSavingsGoal, deleteAccount, deleteCategory, getFormData, type FormData, type MiniAppSummary } from './api'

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

const idr = (n: number) =>
  (n < 0 ? '-Rp' : 'Rp') + Math.abs(n).toLocaleString('id-ID')

export default function Settings({ initData, accounts, liabilities, onDone }: {
  initData: string
  accounts: MiniAppSummary['position']['asset_accounts']
  liabilities: MiniAppSummary['position']['liability_accounts']
  onDone: () => void
}) {
  const [open, setOpen] = useState<Record<string, boolean>>({
    akun: true, kategori: true, addCat: false, addAcc: false, addGoal: false,
  })
  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }))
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

  const visibleCats = allCats.filter((c) => c.active !== false)
  const roots = visibleCats.filter((c) => !c.parent_category_id)
  const childrenOf = (id: number) => visibleCats.filter((c) => c.parent_category_id === id)
  const activeAccounts = accounts.filter((a) => a.active !== false)

  async function removeAccount(id: number, name: string) {
    if (!confirm(`Hapus akun "${name}" bro?\n\nKalau belum ada histori: terhapus permanen. Kalau sudah ada transaksi/goal: dinonaktifkan (disembunyikan), histori tetap aman.`)) return
    try {
      const r = await deleteAccount(initData, id)
      setMsg(r.deleted ? `🗑️ Akun ${name} terhapus` : `🙈 Akun ${name} dinonaktifkan (sudah ada histori)`)
      onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal hapus akun') }
  }
  async function removeCat(id: number, name: string) {
    if (!confirm(`Hapus kategori "${name}" bro?\n\nKalau belum pernah dipakai: terhapus permanen. Kalau sudah ada histori: dinonaktifkan, histori tetap aman.`)) return
    try {
      const r = await deleteCategory(initData, id)
      setMsg(r.deleted ? `🗑️ Kategori ${name} terhapus` : `🙈 Kategori ${name} dinonaktifkan (sudah ada histori)`)
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Gagal hapus kategori') }
  }
  const head = (k: string, title: string, badge?: string) => (
    <button type="button" className="tma-collapse-head" onClick={() => toggle(k)} aria-expanded={open[k]}>
      <span className="tma-card-title">{title}</span>
      {badge && <span className="tma-collapse-badge">{badge}</span>}
      <span className={`tma-chevron${open[k] ? ' open' : ''}`}>▾</span>
    </button>
  )

  return (
    <div className="tma-settings">
      <div className="tma-card">
        {head('akun', '🏦 Akun Saya', `${activeAccounts.length + liabilities.length}`)}
        {open.akun && (<div className="tma-collapse-body">
          {activeAccounts.map((a) => (
            <div className="tma-recent-row" key={a.account_id}>
              <span className="tma-name">🏦 {a.name}
                <small className="tma-muted"> · {(a.subtype ?? 'ASSET').replaceAll('_', ' ')}{a.reserved ? ' · 🔒' : ''}</small></span>
              <strong className={`tma-amt ${a.balance_as_of < 0 ? 'tma-neg' : ''}`}>{idr(a.balance_as_of)}</strong>
              <button type="button" className="tma-del" aria-label={`Hapus akun ${a.name}`}
                onClick={() => removeAccount(a.account_id, a.name)}>🗑️</button>
            </div>
          ))}
          {liabilities.map((l) => (
            <div className="tma-recent-row" key={l.account_id}>
              <span className="tma-name">💳 {l.name}
                <small className="tma-muted"> · {(l.subtype ?? 'LIABILITY').replaceAll('_', ' ')}</small></span>
              <strong className={`tma-amt ${l.balance_as_of > 0 ? 'tma-neg' : 'tma-pos'}`}>
                {l.balance_as_of > 0 ? `utang ${idr(l.balance_as_of)}` : 'lunas ✅'}</strong>
              <button type="button" className="tma-del" aria-label={`Hapus akun ${l.name}`}
                onClick={() => removeAccount(l.account_id, l.name)}>🗑️</button>
            </div>
          ))}
          {activeAccounts.length + liabilities.length === 0 &&
            <p className="tma-muted tma-hint">Belum ada akun bro.</p>}
        </div>)}
      </div>

      <div className="tma-card">
        {head('kategori', '🏷️ Kategori Saya', `${visibleCats.length}`)}
        {open.kategori && (<div className="tma-collapse-body">
          {roots.map((c) => (<div key={c.id}>
            <div className="tma-recent-row">
              <span className="tma-name">{c.tx_type === 'INCOME' ? '🟢' : '🔴'} {c.name}</span>
              <span className="tma-muted">{c.tx_type === 'INCOME' ? 'Income' : 'Expense'}</span>
              <button type="button" className="tma-del" aria-label={`Hapus kategori ${c.name}`}
                onClick={() => removeCat(c.id, c.name)}>🗑️</button>
            </div>
            {childrenOf(c.id).map((ch) => (
              <div className="tma-recent-row tma-sub-row" key={ch.id}>
                <span className="tma-name">↳ {ch.name}</span>
                <span className="tma-muted">Sub</span>
                <button type="button" className="tma-del" aria-label={`Hapus subcategory ${ch.name}`}
                  onClick={() => removeCat(ch.id, ch.name)}>🗑️</button>
              </div>
            ))}
          </div>))}
          {visibleCats.length === 0 && <p className="tma-muted tma-hint">Belum ada kategori bro.</p>}
        </div>)}
      </div>

      <div className="tma-form tma-card">
      {head('addCat', '➕ Kategori Baru')}
      {open.addCat && (<>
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
      </>)}
      {head('addAcc', '➕ Akun Baru')}
      {open.addAcc && (<>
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
      </>)}
      {head('addGoal', '🎯 Savings Goal Baru')}
      {open.addGoal && (<>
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
      </>)}
      {msg && <p className="tma-muted">{msg}</p>}
      </div>
    </div>
  )
}
