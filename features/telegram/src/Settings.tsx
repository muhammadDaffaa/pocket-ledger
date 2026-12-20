import { useEffect, useState } from 'react'
import { createSavingsGoal, deleteAccount, deleteCategory, getFormData, linkCategoryAccount, miniAppError, setWifeGiftParent, unlinkCategoryAccount, type FormData, type MiniAppSummary } from './api'
import { useToast } from './toast'
import { idr, idrRaw } from './privacy'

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

// Display balances masked via privacy.ts; toasts stay raw.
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
  const [giftParent, setGiftParent] = useState(0)
  const [giftNewParent, setGiftNewParent] = useState('')
  useEffect(() => {
    getFormData(initData).then((d) => {
      setAllCats(d.categories)
      setGiftParent(d.wife_gift?.parent_category_id ?? 0)
    }).catch(() => {})
  }, [initData, catRefresh])
  const expenseParents = allCats.filter(
    (c) => c.tx_type === 'EXPENSE' && !c.parent_category_id && c.active !== false)
  // Allocation subcategories may sit under Expense or Allocation
  // roots (e.g. Car Installment under Transport).
  const parentOptions = catType === 'ALLOCATION'
    ? allCats.filter((c) => (c.tx_type === 'EXPENSE' || c.tx_type === 'ALLOCATION')
        && !c.parent_category_id && c.active !== false)
    : expenseParents
  const [editing, setEditing] = useState<FormData['categories'][number] | null>(null)
  const [draft, setDraft] = useState<number[]>([])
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
  async function saveGiftParent() {
    if (busy) return
    const creating = giftParent === -1
    const newName = giftNewParent.trim()
    if (creating && !newName) { toast.error('Failed: type the new parent category name first. Nothing was saved.'); return }
    if (!creating && !giftParent) { toast.error('Failed: pick a main Expense category for Hadiah / uang saku istri first. Nothing was saved.'); return }
    const parentName = creating ? newName : expenseParents.find((c) => c.id === giftParent)?.name
    setBusy('giftParent')
    try {
      const r = await setWifeGiftParent(initData,
        creating ? { newParentName: newName } : { parentCategoryId: giftParent })
      toast.success(`Hadiah / uang saku istri is now under ${r.parent_category_name}${r.created_parent_category ? ' (new parent category created)' : ''}${r.moved_existing_category ? ' (existing category and history moved)' : ''}.`)
      setGiftParent(r.parent_category_id ?? giftParent)
      setGiftNewParent('')
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to move Hadiah / uang saku istri${parentName ? ` under ${parentName}` : ''}: ${e instanceof Error ? e.message : 'unknown error'} Your selection is kept.`)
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
      toast.success(`Account ${accName.trim()} added (${accKind === 'LIABILITY' ? 'liability' : 'asset'}, ${accSubtype.replaceAll('_', ' ')}, ${accKind === 'LIABILITY' ? 'owed' : 'opening balance'} ${idrRaw(opening)}).`)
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
      toast.success(`Savings goal ${goalName.trim()} added: target ${idrRaw(target)}${accName2 ? ` linked to ${accName2} (now reserved)` : ''}${goalDate ? ` by ${goalDate}` : ''}.`)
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
  const suggested = (c: FormData['categories'][number]) =>
    (c.suggested_accounts ?? c.linked_accounts) ?? []
  function openEditor(c: FormData['categories'][number]) {
    setEditing(c)
    setDraft(suggested(c).map((a) => a.id))
  }
  async function saveSuggestion() {
    if (!editing || busy) return
    const cat = editing
    const original = suggested(cat).map((a) => a.id)
    const added = draft.filter((id) => !original.includes(id))
    const removed = original.filter((id) => !draft.includes(id))
    if (!added.length && !removed.length) {
      toast.success(`Suggestion unchanged for ${cat.name}.`)
      setEditing(null)
      return
    }
    setBusy('suggestion')
    try {
      for (const id of added) await linkCategoryAccount(initData, cat.id, id)
      for (const id of removed) await unlinkCategoryAccount(initData, cat.id, id)
      const names = draft
        .map((id) => allAccounts.find((a) => a.id === id)?.name)
        .filter(Boolean).join(', ')
      toast.success(names
        ? `💡 Suggestion saved for ${cat.name}: ${names}.`
        : `💡 Suggestion cleared for ${cat.name}.`)
      setEditing(null)
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to save suggestion for ${cat.name}: ${e instanceof Error ? e.message : 'unknown error'}`)
      // Re-sync the sheet with whatever actually saved, keep the draft.
      try {
        const fresh = await getFormData(initData)
        setAllCats(fresh.categories)
        const fc = fresh.categories.find((c) => c.id === cat.id)
        if (fc) setEditing(fc)
      } catch { /* list refresh on next open */ }
      setCatRefresh((n) => n + 1)
    } finally { setBusy('') }
  }
  const suggestionLine = (c: FormData['categories'][number], sub: boolean) => (
    c.tx_type === 'ALLOCATION' && suggested(c).length > 0 && (
      <div className={`tma-suggestion-line${sub ? ' tma-suggestion-sub' : ''}`}>
        💡 {suggested(c).map((a) => a.name).join(', ')}
      </div>
    )
  )
  const catRow = (c: FormData['categories'][number], sub: boolean) => (
    <div key={c.id}>
      <div className={`tma-recent-row${sub ? ' tma-sub-row' : ''}`}>
        {c.tx_type === 'ALLOCATION' ? (
          <button type="button" className="tma-name tma-cat-open"
            aria-label={`Edit suggestion for ${c.name}`}
            onClick={() => openEditor(c)}>
            {sub ? '↳ 🟣 ' : '🟣 '}{c.name} <span className="tma-cat-chevron" aria-hidden="true">›</span>
          </button>
        ) : (
          <span className="tma-name">{sub ? '↳ ' : c.tx_type === 'INCOME' ? '🟢 ' : '🔴 '}{c.name}</span>
        )}
        <span className="tma-muted">{sub
          ? (c.tx_type === 'ALLOCATION' ? 'Allocation sub' : 'Sub')
          : (c.tx_type === 'INCOME' ? 'Income' : c.tx_type === 'ALLOCATION' ? 'Allocation' : 'Expense')}</span>
        <button type="button" className="tma-del"
          aria-label={`Delete ${sub ? 'subcategory' : 'category'} ${c.name}`}
          onClick={() => removeCat(c.id, c.name)}>🗑️</button>
      </div>
      {suggestionLine(c, sub)}
    </div>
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
            {catRow(c, false)}
            {childrenOf(c.id).map((ch) => catRow(ch, true))}
          </div>))}
          {visibleCats.length === 0 && <p className="tma-muted tma-hint">No categories yet.</p>}
        </div>)}
      </div>

      <div className="tma-form tma-card">
        <div className="tma-card-title">🧺 Hadiah istri</div>
        <p className="tma-muted tma-hint">Subcategory “Hadiah / uang saku istri” sits under this main Expense category. Default: Charity. Pick an existing parent or create a new one right here.</p>
        <label>Parent category
          <select value={giftParent} onChange={(e) => setGiftParent(Number(e.target.value))}>
            <option value={0}>— pick parent —</option>
            {expenseParents.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            <option value={-1}>➕ New parent category</option>
          </select></label>
        {giftParent === -1 && (
          <label>New parent category name
            <input value={giftNewParent} maxLength={80}
              onChange={(e) => setGiftNewParent(e.target.value)}
              placeholder="Keluarga" /></label>)}
        <button className="tma-submit" disabled={busy === 'giftParent'} onClick={saveGiftParent}>{busy === 'giftParent' ? 'Saving…' : 'Save gift parent'}</button>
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
        <p className="tma-muted tma-hint">🟣 Fills budget, not spending. Tap for 💡 suggestion.</p>)}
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
      <p className="tma-muted tma-hint">🔒 Linked account = reserved.</p>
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

      {editing && (
        <div className="tma-sheet-backdrop" onClick={() => !busy && setEditing(null)}>
          <div className="tma-sheet" role="dialog" aria-modal="true"
            aria-label={`Suggestion for ${editing.name}`}
            onClick={(e) => e.stopPropagation()}>
            <div className="tma-sheet-head">
              <strong>🟣 {editing.name}</strong>
              <button type="button" className="tma-del" aria-label="Close"
                onClick={() => setEditing(null)}>✕</button>
            </div>
            <p className="tma-muted tma-hint">💡 Pre-selects this allocation. Optional.</p>
            <div className="tma-sheet-accounts">
              {allAccounts.map((a) => (
                <label key={a.id} className="tma-check-row">
                  <input type="checkbox" checked={draft.includes(a.id)}
                    onChange={(e) => setDraft((d) => e.target.checked
                      ? [...d, a.id] : d.filter((id) => id !== a.id))} />
                  <span className="tma-name">{a.name}</span>
                  <small className="tma-muted">{a.kind === 'LIABILITY' ? 'liability' : 'asset'}</small>
                </label>
              ))}
              {allAccounts.length === 0 &&
                <p className="tma-muted tma-hint">No accounts yet.</p>}
            </div>
            <button type="button" className="tma-submit"
              disabled={busy === 'suggestion'} onClick={saveSuggestion}>
              {busy === 'suggestion' ? 'Saving…' : 'Save suggestion'}</button>
            <button type="button" className="tma-sheet-cancel"
              disabled={busy === 'suggestion'}
              onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}
