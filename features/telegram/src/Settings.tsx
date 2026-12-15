import { useEffect, useState } from 'react'
import { createSavingsGoal, deleteAccount, deleteCategory, getFormData, linkCategoryAccount, miniAppError, unlinkCategoryAccount, type FormData, type MiniAppSummary } from './api'
import { useToast } from './toast'

async function post(initData: string, path: string, body: unknown) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    throw await miniAppError(r, 'Failed',
      'Check your entries — name is required, amounts must be numbers.')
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
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState<Record<string, boolean>>(() => {
    const fallback = { accounts: false, categories: false, addCat: false, addAcc: false, addGoal: false }
    try {
      const raw = sessionStorage.getItem('pl-ui-settings')
      return raw ? { ...fallback, ...JSON.parse(raw) } : fallback
    } catch { return fallback }
  })
  const toggle = (k: string) => setOpen((o) => {
    const next = { ...o, [k]: !o[k] }
    try { sessionStorage.setItem('pl-ui-settings', JSON.stringify(next)) } catch { /* private mode */ }
    return next
  })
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
  // Allocation subcategories may sit under Expense or Allocation
  // roots (e.g. Car Installment under Transport).
  const parentOptions = catType === 'ALLOCATION'
    ? allCats.filter((c) => (c.tx_type === 'EXPENSE' || c.tx_type === 'ALLOCATION')
        && !c.parent_category_id && c.active !== false)
    : expenseParents
  const [linkPick, setLinkPick] = useState<Record<number, number>>({})
  const [accName, setAccName] = useState('')
  const [accKind, setAccKind] = useState('ASSET')
  const [accSubtype, setAccSubtype] = useState('CASH')
  const [accBalance, setAccBalance] = useState('0')
  const [goalName, setGoalName] = useState('')
  const [goalAccount, setGoalAccount] = useState(accounts[0]?.account_id ?? 0)
  const [goalTarget, setGoalTarget] = useState('')
  const [goalDate, setGoalDate] = useState('')

  async function addCategory() {
    if (busy) return
    if (!catName.trim()) { toast.error('Failed: category name is empty. Type a name first. Nothing was saved.'); return }
    const parentName = parentOptions.find((c) => c.id === catParent)?.name
    setBusy('cat')
    try {
      await post(initData, '/api/miniapp/categories', {
        name: catName.trim(), tx_type: catType,
        parent_category_id: catType !== 'INCOME' && catParent ? catParent : null,
      })
      toast.success(`Category ${catName.trim()} added (${catType.toLowerCase()}${parentName ? `, subcategory of ${parentName}` : ''}).`)
      setCatName(''); setCatParent(0); setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to add category ${catName.trim()}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }
  async function addAccount() {
    if (busy) return
    if (!accName.trim()) { toast.error('Failed: account name is empty. Type a name first. Nothing was saved.'); return }
    const opening = Number(accBalance.replace(/\D/g, '')) || 0
    setBusy('acc')
    try {
      await post(initData, '/api/miniapp/accounts', {
        name: accName.trim(), kind: accKind, subtype: accSubtype,
        opening_balance: opening,
      })
      toast.success(`Account ${accName.trim()} added (${accKind === 'LIABILITY' ? 'liability' : 'asset'}, ${accSubtype.replaceAll('_', ' ')}, ${accKind === 'LIABILITY' ? 'owed' : 'opening balance'} ${idr(opening)}).`)
      setAccName(''); setAccBalance('0'); onDone()
    } catch (e) {
      toast.error(`Failed to add account ${accName.trim()}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }
  async function addGoal() {
    if (busy) return
    const target = Number(goalTarget.replace(/\D/g, '')) || 0
    if (!goalName.trim()) { toast.error('Failed: enter a goal name first. Nothing was saved.'); return }
    if (!goalAccount) { toast.error('Failed: pick an account for the goal. Nothing was saved.'); return }
    if (!target) { toast.error('Failed: enter a target amount above Rp0. Nothing was saved.'); return }
    const accName2 = accounts.find((a) => a.account_id === goalAccount)?.name
    setBusy('goal')
    try {
      await createSavingsGoal(initData, {
        name: goalName.trim(), account_id: goalAccount,
        target_amount: target, target_date: goalDate || null,
      })
      toast.success(`Savings goal ${goalName.trim()} added: target ${idr(target)}${accName2 ? ` linked to ${accName2} (now reserved)` : ''}${goalDate ? ` by ${goalDate}` : ''}.`)
      setGoalName(''); setGoalTarget(''); setGoalDate(''); onDone()
    } catch (e) {
      toast.error(`Failed to add savings goal ${goalName.trim()}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }

  const visibleCats = allCats.filter((c) => c.active !== false)
  const roots = visibleCats.filter((c) => !c.parent_category_id)
  const childrenOf = (id: number) => visibleCats.filter((c) => c.parent_category_id === id)
  const activeAccounts = accounts.filter((a) => a.active !== false)

  async function removeAccount(id: number, name: string) {
    if (busy) return
    if (!confirm(`Delete account "${name}"?\n\nIf it has no history: permanently deleted. If it has transactions/goals: deactivated (hidden), history stays safe.`)) return
    setBusy(`delacc-${id}`)
    try {
      const r = await deleteAccount(initData, id)
      toast.success(r.deleted
        ? `Account ${name} deleted.`
        : `Account ${name} deactivated (it has history, so it is hidden instead of deleted).`)
      onDone()
    } catch (e) {
      toast.error(`Failed to delete account ${name}: ${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }
  async function removeCat(id: number, name: string) {
    if (busy) return
    if (!confirm(`Delete category "${name}"?\n\nIf never used: permanently deleted. If it has history: deactivated, history stays safe.`)) return
    setBusy(`delcat-${id}`)
    try {
      const r = await deleteCategory(initData, id)
      toast.success(r.deleted
        ? `Category ${name} deleted.`
        : `Category ${name} deactivated (it has history, so it is hidden instead of deleted).`)
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to delete category ${name}: ${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }
  const allAccounts = [
    ...accounts.filter((a) => a.active !== false)
      .map((a) => ({ id: a.account_id, name: a.name, kind: 'ASSET' })),
    ...liabilities.map((l) => ({ id: l.account_id, name: l.name, kind: 'LIABILITY' })),
  ]
  async function linkAccount(catId: number, catName: string) {
    const accountId = linkPick[catId] || allAccounts[0]?.id
    if (!accountId || busy) return
    const accName = allAccounts.find((a) => a.id === accountId)?.name
    setBusy(`link-${catId}`)
    try {
      await linkCategoryAccount(initData, catId, accountId)
      toast.success(`Default suggestion saved: movements to ${accName} will pre-select ${catName}. You can change or clear it per transaction.`)
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to save default suggestion ${accName} → ${catName}: ${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }
  async function unlinkAccount(catId: number, catName: string,
                               accountId: number, accName: string) {
    if (busy) return
    setBusy(`link-${catId}`)
    try {
      await unlinkCategoryAccount(initData, catId, accountId)
      toast.success(`Default suggestion removed: ${accName} no longer pre-selects ${catName}. Tagged movements keep their allocation.`)
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to remove default suggestion ${accName} → ${catName}: ${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }
  const linkRow = (c: FormData['categories'][number]) => (
    c.tx_type === 'ALLOCATION' && (
      <div className="tma-sub-row">
        <span className="tma-muted">💡 default suggestion: {((c.suggested_accounts ?? c.linked_accounts) ?? []).length
          ? (c.suggested_accounts ?? c.linked_accounts)!.map((l) => (
            <span key={l.id}>{l.name}{' '}
              <button type="button" className="tma-del"
                aria-label={`Remove default suggestion ${l.name} for ${c.name}`}
                onClick={() => unlinkAccount(c.id, c.name, l.id, l.name)}>✖️</button>{' '}
            </span>))
          : 'none'}</span>
        <span>
          <select aria-label={`Default suggestion account for ${c.name}`}
            value={linkPick[c.id] ?? allAccounts[0]?.id ?? ''}
            onChange={(e) => setLinkPick((p) => ({ ...p, [c.id]: Number(e.target.value) }))}>
            {allAccounts.map((a) => (
              <option key={a.id} value={a.id}>{a.name} ({a.kind === 'LIABILITY' ? 'liability' : 'asset'})</option>))}
          </select>
          <button type="button" className="tma-del"
            aria-label={`Set default suggestion account for ${c.name}`}
            disabled={busy === `link-${c.id}`}
            onClick={() => linkAccount(c.id, c.name)}>💡 Set suggestion</button>
        </span>
      </div>
    )
  )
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
        {head('accounts', '🏦 My Accounts', `${activeAccounts.length} asset · ${liabilities.length} liability`)}
                {open.accounts && (<div className="tma-collapse-body">
          {activeAccounts.map((a) => (
            <div className="tma-recent-row" key={a.account_id}>
              <span className="tma-name">🏦 {a.name}
                <small className="tma-muted"> · {(a.subtype ?? 'ASSET').replaceAll('_', ' ')}{a.reserved ? ' · 🔒' : ''}</small></span>
              <strong className={`tma-amt ${a.balance_as_of < 0 ? 'tma-neg' : ''}`}>{idr(a.balance_as_of)}</strong>
              <button type="button" className="tma-del" aria-label={`Delete account ${a.name}`}
                onClick={() => removeAccount(a.account_id, a.name)}>🗑️</button>
            </div>
          ))}
          {liabilities.map((l) => (
            <div className="tma-recent-row" key={l.account_id}>
              <span className="tma-name">💳 {l.name}
                <small className="tma-muted"> · {(l.subtype ?? 'LIABILITY').replaceAll('_', ' ')}</small></span>
              <strong className={`tma-amt ${l.balance_as_of > 0 ? 'tma-neg' : 'tma-pos'}`}>
                {l.balance_as_of > 0 ? `debt ${idr(l.balance_as_of)}` : 'paid off ✅'}</strong>
              <button type="button" className="tma-del" aria-label={`Delete account ${l.name}`}
                onClick={() => removeAccount(l.account_id, l.name)}>🗑️</button>
            </div>
          ))}
          {activeAccounts.length + liabilities.length === 0 &&
            <p className="tma-muted tma-hint">No accounts yet.</p>}
        </div>)}
      </div>

      <div className="tma-card">
        {head('categories', '🏷️ My Categories', `${roots.length} parent · ${visibleCats.length - roots.length} sub`)}
                {open.categories && (<div className="tma-collapse-body">
          {roots.map((c) => (<div key={c.id}>
            <div className="tma-recent-row">
              <span className="tma-name">{c.tx_type === 'INCOME' ? '🟢' : c.tx_type === 'ALLOCATION' ? '🟣' : '🔴'} {c.name}</span>
              <span className="tma-muted">{c.tx_type === 'INCOME' ? 'Income' : c.tx_type === 'ALLOCATION' ? 'Allocation' : 'Expense'}</span>
              <button type="button" className="tma-del" aria-label={`Delete category ${c.name}`}
                onClick={() => removeCat(c.id, c.name)}>🗑️</button>
            </div>
            {linkRow(c)}
            {childrenOf(c.id).map((ch) => (<div key={ch.id}>
              <div className="tma-recent-row tma-sub-row">
                <span className="tma-name">↳ {ch.tx_type === 'ALLOCATION' ? '🟣 ' : ''}{ch.name}</span>
                <span className="tma-muted">{ch.tx_type === 'ALLOCATION' ? 'Allocation sub' : 'Sub'}</span>
                <button type="button" className="tma-del" aria-label={`Delete subcategory ${ch.name}`}
                  onClick={() => removeCat(ch.id, ch.name)}>🗑️</button>
              </div>
              {linkRow(ch)}
            </div>))}
          </div>))}
          {visibleCats.length === 0 && <p className="tma-muted tma-hint">No categories yet.</p>}
        </div>)}
      </div>

      <div className="tma-form tma-card">
      {head('addCat', '➕ New Category')}
      {open.addCat && (<>
      <label>New category
        <input value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Transport" /></label>
      <label>Type
        <select value={catType} onChange={(e) => { setCatType(e.target.value); setCatParent(0) }}>
          <option value="EXPENSE">🔴 Expense</option><option value="INCOME">🟢 Income</option>
          <option value="ALLOCATION">🟣 Allocation</option>
        </select></label>
      {catType !== 'INCOME' && (
        <label>Parent (optional)
          <select value={catParent} onChange={(e) => setCatParent(Number(e.target.value))}>
            <option value={0}>— main category —</option>
            {parentOptions.map((c) => <option key={c.id} value={c.id}>{c.name}{c.tx_type === 'ALLOCATION' ? ' 🟣' : ''}</option>)}
          </select></label>)}
      {catType === 'ALLOCATION' && (
        <p className="tma-muted tma-hint">🟣 Tag transfers/repayments with this allocation to fill its budget — not spending. Optionally set a default-suggestion account after adding.</p>)}
      <button className="tma-submit" disabled={busy === 'cat'} onClick={addCategory}>{busy === 'cat' ? 'Saving…' : '➕ Add Category'}</button>
      </>)}
      {head('addAcc', '➕ New Account')}
      {open.addAcc && (<>
      <label>New account
        <input value={accName} onChange={(e) => setAccName(e.target.value)} placeholder={accKind === 'LIABILITY' ? 'BCA credit card' : 'BCA'} /></label>
      <label>Kind
        <select value={accKind} onChange={(e) => {
          setAccKind(e.target.value)
          setAccSubtype(e.target.value === 'LIABILITY' ? 'CREDIT_CARD' : 'CASH')
        }}>
          <option value="ASSET">🏦 Asset</option>
          <option value="LIABILITY">💳 Liability</option>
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
      <button className="tma-submit" disabled={busy === 'acc'} onClick={addAccount}>{busy === 'acc' ? 'Saving…' : '➕ Add Account'}</button>
      </>)}
      {head('addGoal', '🎯 New Savings Goal')}
      {open.addGoal && (<>
      <p className="tma-muted tma-hint">🔒 Linked account becomes reserved.</p>
      <label>Goal name
        <input value={goalName} onChange={(e) => setGoalName(e.target.value)} placeholder="Emergency fund" /></label>
      <label>Linked account
        <select value={goalAccount} onChange={(e) => setGoalAccount(Number(e.target.value))}>
          {accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.name}</option>)}
        </select></label>
      <label>Target amount (Rp)
        <input inputMode="numeric" value={goalTarget} onChange={(e) => setGoalTarget(e.target.value.replace(/\D/g, ''))} placeholder="10000000" /></label>
      <label>Target date (optional)
        <input type="date" value={goalDate} onChange={(e) => setGoalDate(e.target.value)} /></label>
      <button className="tma-submit" disabled={busy === 'goal'} onClick={addGoal}>{busy === 'goal' ? 'Saving…' : '🎯 Add Savings Goal'}</button>
      </>)}
      </div>
    </div>
  )
}
