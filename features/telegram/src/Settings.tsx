import { useEffect, useState } from 'react'
import { createSavingsGoal, deleteAccount, deleteCategory, deleteSavingsGoal, getFormData, updateCategory, linkCategoryAccount, miniAppError, setWifeGiftParent, unlinkCategoryAccount, updateAccount, type FormData, type MiniAppSummary } from './api'
import SavingsGoalEditor, { formatTargetInput } from './SavingsGoalEditor'
import GoalBreakdown from './GoalBreakdown'
import { useToast } from './toast'
import { idr, idrRaw, money } from './privacy'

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
type AccountRow = MiniAppSummary['position']['asset_accounts'][number]

export default function Settings({ initData, accounts, liabilities, goals, onDone }: {
  initData: string
  accounts: MiniAppSummary['position']['asset_accounts']
  liabilities: MiniAppSummary['position']['liability_accounts']
  goals?: MiniAppSummary['goals']
  onDone: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState<Record<string, boolean>>(() => {
    const fallback = { accounts: false, categories: false, addCat: false, addAcc: false, addGoal: false, goals: false }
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
  const [wifeGift, setWifeGift] = useState<FormData['wife_gift']>(undefined)
  useEffect(() => {
    getFormData(initData).then((d) => {
      setAllCats(d.categories)
      setWifeGift(d.wife_gift)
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
  const [editingCat, setEditingCat] = useState<{
    id: number; name: string; tx_type: string; parent: number } | null>(null)
  function openCatEditor(c: FormData['categories'][number]) {
    setEditingCat({ id: c.id, name: c.name, tx_type: c.tx_type,
      parent: c.parent_category_id ?? 0 })
  }
  async function saveCatEdit() {
    if (!editingCat || busy) return
    if (!editingCat.name.trim()) {
      toast.error('Failed: category name is empty. Nothing was saved.'); return
    }
    const cat = editingCat
    setBusy('editcat')
    try {
      const r = await updateCategory(initData, cat.id, {
        name: cat.name.trim(), tx_type: cat.tx_type,
        parent_category_id: cat.tx_type !== 'INCOME' && cat.parent
          ? cat.parent : null,
      })
      toast.success(`Category ${r.name} updated (${r.tx_type.toLowerCase()}). History unchanged.`)
      setEditingCat(null); setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      toast.error(`Failed to edit category ${cat.name}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }
  const [accName, setAccName] = useState('')
  const [accKind, setAccKind] = useState('ASSET')
  const [accSubtype, setAccSubtype] = useState('CASH')
  const [accBalance, setAccBalance] = useState('0')
  const [accDescription, setAccDescription] = useState('')
  const [accCreditLimit, setAccCreditLimit] = useState('')
  const [goalName, setGoalName] = useState('')
  const [goalAccounts, setGoalAccounts] = useState<number[]>([])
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
  async function saveGiftParent(nextParent: number) {
    if (busy || !nextParent || nextParent === giftParent) return
    const parentName = expenseParents.find((c) => c.id === nextParent)?.name
    const previous = giftParent
    setGiftParent(nextParent)
    setBusy('giftParent')
    try {
      const r = await setWifeGiftParent(initData, { parentCategoryId: nextParent })
      toast.success(`Hadiah / uang saku istri is now under ${r.parent_category_name}${r.moved_existing_category ? ' (existing category and history moved)' : ''}.`)
      setGiftParent(r.parent_category_id ?? nextParent)
      setCatRefresh((n) => n + 1); onDone()
    } catch (e) {
      setGiftParent(previous)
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
        description: accDescription.trim() || null,
        ...(accKind === 'LIABILITY' && accSubtype === 'CREDIT_CARD'
          ? { credit_limit: Number(accCreditLimit.replace(/\D/g, '')) || null }
          : {}),
      })
      toast.success(`Account ${accName.trim()} added (${accKind === 'LIABILITY' ? 'liability' : 'asset'}, ${accSubtype.replaceAll('_', ' ')}, ${accKind === 'LIABILITY' ? 'owed' : 'opening balance'} ${idrRaw(opening)}).`)
      setAccName(''); setAccBalance('0'); setAccDescription(''); setAccCreditLimit(''); onDone()
    } catch (e) {
      toast.error(`Failed to add account ${accName.trim()}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }
  async function addGoal() {
    if (busy) return
    const target = Number(goalTarget.replace(/\D/g, '')) || 0
    if (!goalName.trim()) { toast.error('Failed: enter a goal name first. Nothing was saved.'); return }
    if (!target) { toast.error('Failed: enter a target amount above Rp0. Nothing was saved.'); return }
    const linkedNames = accounts
      .filter((a) => goalAccounts.includes(a.account_id))
      .map((a) => a.name)
    setBusy('goal')
    try {
      await createSavingsGoal(initData, {
        name: goalName.trim(), account_ids: goalAccounts,
        target_amount: target, target_date: goalDate || null,
      })
      toast.success(`Savings goal ${goalName.trim()} added: target ${idrRaw(target)}${linkedNames.length ? ` linked to ${linkedNames.join(', ')} (now reserved)` : ' with no linked account'}${goalDate ? ` by ${goalDate}` : ''}.`)
      setGoalName(''); setGoalAccounts([]); setGoalTarget(''); setGoalDate(''); onDone()
    } catch (e) {
      toast.error(`Failed to add savings goal ${goalName.trim()}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }

  const visibleCats = allCats.filter((c) => c.active !== false)
  const roots = visibleCats.filter((c) => !c.parent_category_id)
  const childrenOf = (id: number) => visibleCats.filter(
    (c) => c.parent_category_id === id && c.id !== wifeGift?.gift_category_id)
  const giftRow = wifeGift && (
    <div className="tma-recent-row tma-sub-row">
      <span className="tma-name">↳ 🧺 {wifeGift.gift_category_name}</span>
      <label className="tma-muted">Parent
        <select aria-label={`Parent for ${wifeGift.gift_category_name}`}
          value={giftParent} disabled={busy === 'giftParent'}
          onChange={(e) => saveGiftParent(Number(e.target.value))}>
          {expenseParents.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select></label>
    </div>
  )
  const activeAccounts = accounts.filter((a) => a.active !== false)

  const [editingAcc, setEditingAcc] = useState<{
    id: number; kind: string; name: string; subtype: string;
    reserved: boolean; active: boolean; description: string;
    creditLimit: string } | null>(null)
  function openAccEditor(a: AccountRow & { credit_limit?: number | null }, kind: string) {
    setEditingAcc({ id: a.account_id, kind, name: a.name,
      subtype: a.subtype ?? (kind === 'LIABILITY' ? 'LOAN' : 'CASH'),
      reserved: !!a.reserved, active: a.active !== false,
      description: a.description ?? '',
      creditLimit: a.credit_limit ? String(a.credit_limit) : '' })
  }
  async function saveAccEdit() {
    if (!editingAcc || busy) return
    if (!editingAcc.name.trim()) {
      toast.error('Failed: account name is empty. Nothing was saved.'); return
    }
    const acc = editingAcc
    setBusy('editacc')
    try {
      const creditLimit = Number(acc.creditLimit.replace(/\D/g, '')) || null
      const r = await updateAccount(initData, acc.id, {
        name: acc.name.trim(), subtype: acc.subtype,
        ...(acc.kind === 'ASSET' ? { is_reserved: acc.reserved } : {}),
        active: acc.active,
        description: acc.description.trim() || null,
        ...(acc.kind === 'LIABILITY' && acc.subtype === 'CREDIT_CARD'
          ? { credit_limit: creditLimit } : {}),
      })
      toast.success(`Account ${r.name} updated (${r.subtype.replaceAll('_', ' ')}${r.is_reserved ? ', reserved 🔒' : ''}${r.active ? '' : ', inactive'}). Balance and history unchanged.`)
      setEditingAcc(null); onDone()
    } catch (e) {
      toast.error(`Failed to edit account ${acc.name}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }
  const [editingGoal, setEditingGoal] = useState<MiniAppSummary['goals'][number] | null>(null)
  async function removeGoal(id: number, name: string) {
    if (busy) return
    if (!confirm(`Delete savings goal "${name}"?\n\nIf it is empty (no allocations and no linked-account history): permanently deleted. If it has history: deactivated (hidden). Account balance, reserved status and transactions stay unchanged.`)) return
    setBusy(`delgoal-${id}`)
    try {
      const r = await deleteSavingsGoal(initData, id)
      toast.success(r.deleted
        ? `Savings goal ${name} deleted. Account balance and reserved status unchanged.`
        : `Savings goal ${name} deactivated (it has history). Account balance and reserved status unchanged.`)
      onDone()
    } catch (e) {
      toast.error(`Failed to delete savings goal ${name}: ${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }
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
      <div className={`tma-cat-row${sub ? ' tma-sub-row' : ''}`}>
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
          aria-label={`Edit ${sub ? 'subcategory' : 'category'} ${c.name}`}
          onClick={() => openCatEditor(c)}>✏️</button>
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
          {accounts.map((a) => (
            <div className="tma-account-row" key={a.account_id}>
              <span className="tma-name">🏦 {a.name}
                <small className="tma-muted"> · {(a.subtype ?? 'ASSET').replaceAll('_', ' ')}{a.reserved ? ' · 🔒' : ''}{a.active === false ? ' · inactive' : ''}</small>
                {a.description && <small className="tma-muted tma-account-description">{a.description}</small>}</span>
              <strong className={`tma-amt ${a.balance_as_of < 0 ? 'tma-neg' : ''}`}>{money(a.balance_as_of, a.currency)}</strong>
              <button type="button" className="tma-del" aria-label={`Edit account ${a.name}`}
                onClick={() => openAccEditor(a, 'ASSET')}>✏️</button>
              <button type="button" className="tma-del" aria-label={`Delete account ${a.name}`}
                onClick={() => removeAccount(a.account_id, a.name)}>🗑️</button>
            </div>
          ))}
          {liabilities.map((l) => (
            <div className="tma-account-row" key={l.account_id}>
              <span className="tma-name">💳 {l.name}
                <small className="tma-muted"> · {(l.subtype ?? 'LIABILITY').replaceAll('_', ' ')}</small>
                {l.description && <small className="tma-muted tma-account-description">{l.description}</small>}</span>
              <strong className={`tma-amt ${l.balance_as_of > 0 ? 'tma-neg' : 'tma-pos'}`}>
                {l.balance_as_of > 0 ? `debt ${idr(l.balance_as_of)}` : 'paid off ✅'}</strong>
              <button type="button" className="tma-del" aria-label={`Edit account ${l.name}`}
                onClick={() => openAccEditor(l, 'LIABILITY')}>✏️</button>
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
            {wifeGift?.parent_category_id === c.id && giftRow}
          </div>))}
          {wifeGift && !roots.some((c) => c.id === wifeGift.parent_category_id) && giftRow}
          {visibleCats.length === 0 && <p className="tma-muted tma-hint">No categories yet.</p>}
        </div>)}
      </div>

      <div className="tma-card">
        {head('goals', '🎯 My Savings Goals', `${(goals ?? []).length} goal`)}
        {open.goals && (<div className="tma-collapse-body">
          {(goals ?? []).map((g) => (
            <div className="tma-goal-block" key={g.id}>
            <div className="tma-grid-row tma-goal-row">
              <span className="tma-name">🎯 {g.name}
                <small className="tma-muted"> · {idr(g.current_saved ?? g.current_amount ?? 0)} / {idr(g.target_amount ?? 0)}</small></span>
              <button type="button" className="tma-del"
                aria-label={`Edit savings goal ${g.name}`}
                onClick={() => setEditingGoal(g)}>✏️</button>
              <button type="button" className="tma-del"
                aria-label={`Delete savings goal ${g.name}`}
                onClick={() => removeGoal(g.id, g.name)}>🗑️</button>
            </div>
            <GoalBreakdown goal={g} />
            </div>
          ))}
          {(goals ?? []).length === 0 &&
            <p className="tma-muted tma-hint">No savings goals yet.</p>}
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
      <label>Location / rekening (optional)
        <input value={accDescription} maxLength={500}
          onChange={(e) => setAccDescription(e.target.value)}
          placeholder="e.g. Stockbit, Ajaib, BCA …" /></label>
      {accKind === 'LIABILITY' && accSubtype === 'CREDIT_CARD' && (
        <label>Limit CC (Rp, optional)
          <input inputMode="numeric" value={accCreditLimit}
            onChange={(e) => setAccCreditLimit(e.target.value.replace(/\D/g, ''))}
            placeholder="cth 7000000 — kosong = tidak ditampilkan" /></label>
      )}
      <button className="tma-submit" disabled={busy === 'acc'} onClick={addAccount}>{busy === 'acc' ? 'Saving…' : '➕ Add Account'}</button>
      </>)}
      {head('addGoal', '🎯 New Savings Goal')}
      {open.addGoal && (<>
      <p className="tma-muted tma-hint">Linked accounts are optional; full balance of each counts. Linking marks them 🔒 reserved. One account can belong to one active goal.</p>
      <label>Goal name
        <input value={goalName} onChange={(e) => setGoalName(e.target.value)} placeholder="Emergency fund" /></label>
      <fieldset className="tma-linked-accounts">
        <legend>Linked accounts</legend>
        {activeAccounts.map((a) => (
          <label key={a.account_id} className="tma-check-row">
            <input type="checkbox"
              aria-label={`Link ${a.name} to new savings goal`}
              checked={goalAccounts.includes(a.account_id)}
              onChange={(e) => setGoalAccounts((ids) => e.target.checked
                ? [...ids, a.account_id]
                : ids.filter((id) => id !== a.account_id))} />
            <span className="tma-name">{a.name}
              <small className="tma-muted"> · {money(a.balance_as_of, a.currency)}{a.currency === 'USD' ? ' · USD' : ''}</small>
              {a.description && <small className="tma-muted tma-account-description">📍 {a.description}</small>}</span>
          </label>))}
        {activeAccounts.length === 0 &&
          <p className="tma-muted tma-hint">No active asset accounts.</p>}
      </fieldset>
      <label>Target amount
        <input inputMode="numeric" value={formatTargetInput(goalTarget)} onChange={(e) => setGoalTarget(e.target.value.replace(/\D/g, ''))} placeholder="Rp10.000.000" aria-label="Target amount in rupiah" /></label>
      <label>Target date (optional)
        <input type="date" value={goalDate} onChange={(e) => setGoalDate(e.target.value)} /></label>
      <button className="tma-submit" disabled={busy === 'goal'} onClick={addGoal}>{busy === 'goal' ? 'Saving…' : '🎯 Add Savings Goal'}</button>
      </>)}
      </div>

      {editingGoal && (
        <SavingsGoalEditor initData={initData} goal={editingGoal}
          accounts={accounts} onClose={() => setEditingGoal(null)}
          onDone={onDone} />
      )}

      {editingAcc && (
        <div className="tma-sheet-backdrop" onClick={() => !busy && setEditingAcc(null)}>
          <div className="tma-sheet" role="dialog" aria-modal="true"
            aria-label={`Edit account ${editingAcc.name}`}
            onClick={(e) => e.stopPropagation()}>
            <div className="tma-sheet-head">
              <strong>✏️ Edit account</strong>
              <button type="button" className="tma-del" aria-label="Close"
                onClick={() => setEditingAcc(null)}>✕</button>
            </div>
            <label>Account name
              <input value={editingAcc.name}
                onChange={(e) => setEditingAcc({ ...editingAcc, name: e.target.value })} /></label>
            <label>Location / rekening (optional)
              <input value={editingAcc.description} maxLength={500}
                placeholder="Optional note — leave blank to clear"
                onChange={(e) => setEditingAcc({ ...editingAcc, description: e.target.value })} /></label>
            <label>Subtype
              <select value={editingAcc.subtype}
                onChange={(e) => setEditingAcc({ ...editingAcc, subtype: e.target.value })}>
                {editingAcc.kind === 'LIABILITY' ? (<>
                  <option value="CREDIT_CARD">Credit Card</option>
                  <option value="PERSONAL_DEBT">Personal Debt</option>
                  <option value="PAYLATER">Paylater</option>
                  <option value="LOAN">Loan</option>
                </>) : (<>
                  <option>CASH</option><option>CHECKING</option>
                  <option>SAVINGS</option><option>EWALLET</option>
                  <option value="SAVINGS_FUND">Savings Fund</option>
                </>)}
                {!['CASH','CHECKING','SAVINGS','EWALLET','SAVINGS_FUND',
                   'CREDIT_CARD','PERSONAL_DEBT','PAYLATER','LOAN']
                   .includes(editingAcc.subtype) &&
                  <option value={editingAcc.subtype}>{editingAcc.subtype}</option>}
              </select></label>
            {editingAcc.kind === 'LIABILITY' && editingAcc.subtype === 'CREDIT_CARD' && (
              <label>Limit CC (Rp, optional)
                <input value={editingAcc.creditLimit} inputMode="numeric"
                  placeholder="cth 7000000 — kosong = tidak ditampilkan"
                  onChange={(e) => setEditingAcc({ ...editingAcc, creditLimit: e.target.value })} /></label>
            )}
            {editingAcc.kind === 'ASSET' && (
              <label className="tma-check-row">
                <input type="checkbox" checked={editingAcc.reserved}
                  onChange={(e) => setEditingAcc({ ...editingAcc, reserved: e.target.checked })} />
                <span className="tma-name">🔒 Reserved (excluded from available)</span>
              </label>)}
            <label className="tma-check-row">
              <input type="checkbox" checked={editingAcc.active}
                onChange={(e) => setEditingAcc({ ...editingAcc, active: e.target.checked })} />
              <span className="tma-name">Active</span>
            </label>
            <p className="tma-muted tma-hint">Balance and history stay unchanged.</p>
            <button type="button" className="tma-submit"
              disabled={busy === 'editacc'} onClick={saveAccEdit}>
              {busy === 'editacc' ? 'Saving…' : 'Save account'}</button>
            <button type="button" className="tma-sheet-cancel"
              disabled={busy === 'editacc'}
              onClick={() => setEditingAcc(null)}>Cancel</button>
          </div>
        </div>
      )}

      {editingCat && (
        <div className="tma-sheet-backdrop" onClick={() => !busy && setEditingCat(null)}>
          <div className="tma-sheet" role="dialog" aria-modal="true"
            aria-label={`Edit category ${editingCat.name}`}
            onClick={(e) => e.stopPropagation()}>
            <div className="tma-sheet-head">
              <strong>✏️ Edit category</strong>
              <button type="button" className="tma-del" aria-label="Close"
                onClick={() => setEditingCat(null)}>✕</button>
            </div>
            <label>Category name
              <input value={editingCat.name} maxLength={80}
                onChange={(e) => setEditingCat({ ...editingCat, name: e.target.value })} /></label>
            <label>Type
              <select value={editingCat.tx_type}
                onChange={(e) => setEditingCat({ ...editingCat,
                  tx_type: e.target.value,
                  parent: e.target.value === 'INCOME' ? 0 : editingCat.parent })}>
                <option value="EXPENSE">🔴 Expense</option>
                <option value="INCOME">🟢 Income</option>
                <option value="ALLOCATION">🟣 Allocation</option>
              </select></label>
            {editingCat.tx_type !== 'INCOME' && (
              <label>Parent (optional)
                <select value={editingCat.parent}
                  onChange={(e) => setEditingCat({ ...editingCat,
                    parent: Number(e.target.value) })}>
                  <option value={0}>— main category —</option>
                  {allCats.filter((c) => c.id !== editingCat.id
                    && !c.parent_category_id && c.active !== false
                    && (editingCat.tx_type === 'ALLOCATION'
                      ? (c.tx_type === 'EXPENSE' || c.tx_type === 'ALLOCATION')
                      : c.tx_type === 'EXPENSE'))
                    .map((c) => <option key={c.id} value={c.id}>{c.name}{c.tx_type === 'ALLOCATION' ? ' 🟣' : ''}</option>)}
                </select></label>)}
            <p className="tma-muted tma-hint">Rename anytime. Type/parent change is blocked when transaction or budget history exists — history stays safe.</p>
            <button type="button" className="tma-submit"
              disabled={busy === 'editcat'} onClick={saveCatEdit}>
              {busy === 'editcat' ? 'Saving…' : 'Save category'}</button>
            <button type="button" className="tma-sheet-cancel"
              disabled={busy === 'editcat'}
              onClick={() => setEditingCat(null)}>Cancel</button>
          </div>
        </div>
      )}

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
