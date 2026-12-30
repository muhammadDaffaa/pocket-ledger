import { useEffect, useState } from 'react'
import { createSavingsGoal, deleteAccount, deleteCategory, deleteSavingsGoal, getFormData, updateCategory, linkCategoryAccount, miniAppError, setWifeGiftParent, unlinkCategoryAccount, updateAccount, type FormData, type MiniAppSummary } from './api'
import SavingsGoalEditor, { formatTargetInput } from './SavingsGoalEditor'
import ArchitectureDiagram from './ArchitectureDiagram'
import GoalBreakdown from './GoalBreakdown'
import { useToast } from './toast'
import { idr, idrRaw, money } from './privacy'
import { BrandLogo, BrandLogoAttribution, Card, EditorSheet, Pill, Sheet } from './components'
import ActionSheet from './screens/action-sheet'
import { Icon } from './components/icons'
import { CategoryChip } from './category-visual'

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
  // G7: destructive confirmations via Sheet (was native confirm()).
  const [pending, setPending] = useState<{
    title: string; description: string; run: () => Promise<void>
  } | null>(null)
  const [open, setOpen] = useState<Record<string, boolean>>(() => {
    const fallback = { accounts: false, categories: false, addCat: false, addAcc: false, addGoal: false, goals: false, about: false }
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
    <div className="pl-recent-row pl-sub-row">
      <span className="pl-name">↳  {wifeGift.gift_category_name}</span>
      <label className="pl-muted">Parent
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
      toast.success(`Account ${r.name} updated (${r.subtype.replaceAll('_', ' ')}${r.is_reserved ? ', reserved' : ''}${r.active ? '' : ', inactive'}). Balance and history unchanged.`)
      setEditingAcc(null); onDone()
    } catch (e) {
      toast.error(`Failed to edit account ${acc.name}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept.`)
    } finally { setBusy('') }
  }
  const [editingGoal, setEditingGoal] = useState<MiniAppSummary['goals'][number] | null>(null)
  // UI v2 Fase 5: tap row -> action sheet; categories collapsible.
  const [accountAction, setAccountAction] = useState<{
    row: AccountRow & { credit_limit?: number | null }; kind: string
  } | null>(null)
  const [catAction, setCatAction] = useState<
    FormData['categories'][number] | null>(null)
  const [expandedCats, setExpandedCats] = useState<Record<number, boolean>>({})
  function removeGoal(id: number, name: string) {
    if (busy) return
    setPending({
      title: `Delete savings goal "${name}"?`,
      description: 'If it is empty (no allocations and no linked-account history): permanently deleted. If it has history: deactivated (hidden). Account balance, reserved status and transactions stay unchanged.',
      run: () => doRemoveGoal(id, name),
    })
  }
  async function doRemoveGoal(id: number, name: string) {
    if (busy) return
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
  function removeAccount(id: number, name: string) {
    if (busy) return
    setPending({
      title: `Delete account "${name}"?`,
      description: 'If it has no history: permanently deleted. If it has transactions/goals: deactivated (hidden), history stays safe.',
      run: () => doRemoveAccount(id, name),
    })
  }
  async function doRemoveAccount(id: number, name: string) {
    if (busy) return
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
  function removeCat(id: number, name: string) {
    if (busy) return
    setPending({
      title: `Delete category "${name}"?`,
      description: 'If never used: permanently deleted. If it has history: deactivated, history stays safe.',
      run: () => doRemoveCat(id, name),
    })
  }
  async function doRemoveCat(id: number, name: string) {
    if (busy) return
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
        ? `Suggestion saved for ${cat.name}: ${names}.`
        : `Suggestion cleared for ${cat.name}.`)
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
      <div className={`pl-suggestion-line${sub ? ' pl-suggestion-sub' : ''}`}>
        Suggested: {suggested(c).map((a) => a.name).join(', ')}
      </div>
    )
  )
  const catTypeLabel = (c: FormData['categories'][number], sub: boolean) =>
    sub
      ? (c.tx_type === 'ALLOCATION' ? 'Allocation sub' : 'Sub')
      : (c.tx_type === 'INCOME' ? 'Income'
        : c.tx_type === 'ALLOCATION' ? 'Allocation' : 'Expense')
  const catRow = (c: FormData['categories'][number], sub: boolean,
    hasChildren = false) => (
    <div key={c.id}>
      <button type="button" className="pl2-cat-row"
        aria-label={`Category actions for ${c.name}`}
        onClick={() => setCatAction(c)}>
        <CategoryChip name={c.name} size={32} />
        <span className="pl2-acc-main">
          <strong>{c.name}</strong>
          <small>{catTypeLabel(c, sub)}</small>
        </span>
        {!hasChildren && <Icon name="chevronRight" size={18} />}
      </button>
      {suggestionLine(c, sub)}
    </div>
  )
  const isLockedAccount = (a: AccountRow) => !!a.reserved
    || ['STOCKS', 'MUTUAL_FUND', 'BROKERAGE', 'INVESTMENT', 'SAVINGS_FUND']
      .includes((a.subtype ?? '').toUpperCase())
  const accountGroups = [
    { id: 'usable', title: 'Usable',
      rows: accounts.filter((a) => !isLockedAccount(a)) },
    { id: 'locked', title: 'Locked',
      rows: accounts.filter((a) => isLockedAccount(a)) },
  ]
  const head = (k: string, title: string, badge?: string) => (
    <button type="button" className="pl-collapse-head" onClick={() => toggle(k)} aria-expanded={open[k]}>
      <span className="pl-card-title">{title}</span>
      {badge && <Pill>{badge}</Pill>}
      <span className={`pl-chevron${open[k] ? ' open' : ''}`}>▾</span>
    </button>
  )

  return (
    <div className="pl-settings">
      <Card>
        {head('accounts', 'My Accounts', `${activeAccounts.length} asset · ${liabilities.length} liability`)}
                {open.accounts && (<div className="pl-collapse-body">
          {accountGroups.map((group) => group.rows.length > 0 && (
            <div className="pl2-acc-group" key={group.id}>
              <h3 className="pl2-acc-group-title">
                {group.id === 'locked' && <Icon name="lock" size={14} />}
                {group.title} · {group.rows.length}
              </h3>
              {group.rows.map((a) => (
                <button type="button" className="pl2-acc-row"
                  key={a.account_id}
                  aria-label={`Account actions for ${a.name}`}
                  onClick={() => setAccountAction({ row: a, kind: 'ASSET' })}>
                  <BrandLogo name={a.name} description={a.description} size={32} decorative />
                  <span className="pl2-acc-main">
                    <strong>{a.name}</strong>
                    <small>{(a.subtype ?? 'ASSET').replaceAll('_', ' ')}
                      {a.reserved ? ' · reserved' : ''}
                      {a.currency === 'USD' ? ' · USD, separate' : ''}
                      {a.active === false ? ' · inactive' : ''}
                      {a.description ? ` · ${a.description}` : ''}</small>
                  </span>
                  <strong className={`pl2-acc-amt ${a.balance_as_of < 0 ? 'pl-neg' : ''}`}>
                    {money(a.balance_as_of, a.currency)}</strong>
                  <Icon name="chevronRight" size={18} />
                </button>
              ))}
            </div>
          ))}
          {liabilities.length > 0 && (
            <div className="pl2-acc-group">
              <h3 className="pl2-acc-group-title">Debt · {liabilities.length}</h3>
              {liabilities.map((l) => (
                <button type="button" className="pl2-acc-row"
                  key={l.account_id}
                  aria-label={`Account actions for ${l.name}`}
                  onClick={() => setAccountAction({ row: l, kind: 'LIABILITY' })}>
                  <BrandLogo name={l.name} description={l.description} size={32} decorative />
                  <span className="pl2-acc-main">
                    <strong>{l.name}</strong>
                    <small>{(l.subtype ?? 'LIABILITY').replaceAll('_', ' ')}
                      {l.active === false ? ' · inactive' : ''}
                      {l.description ? ` · ${l.description}` : ''}</small>
                  </span>
                  <strong className={`pl2-acc-amt ${l.balance_as_of > 0 ? 'pl-neg' : 'pl-pos'}`}>
                    {l.balance_as_of > 0 ? `debt ${idr(l.balance_as_of)}` : 'paid off'}</strong>
                  <Icon name="chevronRight" size={18} />
                </button>
              ))}
            </div>
          )}
          {activeAccounts.length + liabilities.length === 0 &&
            <p className="pl-muted pl-hint">No accounts yet — add one below to start tracking.</p>}
        </div>)}
      </Card>

      <Card>
        {head('categories', 'My Categories', `${roots.length} parent · ${visibleCats.length - roots.length} sub`)}
                {open.categories && (<div className="pl-collapse-body">
          {roots.map((c) => {
            const children = childrenOf(c.id)
            const hasGift = wifeGift?.parent_category_id === c.id
            const expanded = !!expandedCats[c.id]
            return (
              <div className="pl2-cat-parent" key={c.id}>
                <div className="pl2-cat-line">
                  {catRow(c, false, children.length > 0 || hasGift)}
                  {(children.length > 0 || hasGift) && (
                    <button type="button" className="pl2-cat-toggle"
                      aria-expanded={expanded}
                      aria-label={`${expanded ? 'Collapse' : 'Expand'} subcategories of ${c.name}`}
                      onClick={() => setExpandedCats((m) => ({
                        ...m, [c.id]: !expanded }))}>
                      <Icon name={expanded ? 'chevronDown' : 'chevronRight'}
                        size={20} />
                    </button>
                  )}
                </div>
                {expanded && (
                  <div className="pl2-cat-children">
                    {children.map((ch) => catRow(ch, true))}
                    {wifeGift?.parent_category_id === c.id && giftRow}
                  </div>
                )}
                {!expanded && (children.length > 0 || hasGift) && (
                  <p className="pl-muted pl-hint">
                    {children.length + (hasGift ? 1 : 0)} subcategories — tap the arrow to open</p>
                )}
              </div>
            )
          })}
          {wifeGift && !roots.some((c) => c.id === wifeGift.parent_category_id) && giftRow}
          {visibleCats.length === 0 && <p className="pl-muted pl-hint">No categories yet — add one in New Category below.</p>}
        </div>)}
      </Card>

      <Card>
        {head('goals', 'My Savings Goals', `${(goals ?? []).length} goal`)}
        {open.goals && (<div className="pl-collapse-body">
          {(goals ?? []).map((g) => (
            <div className="pl-goal-block" key={g.id}>
            <div className="pl-grid-row pl-goal-row">
              <CategoryChip name={g.name} size={32} />
              <span className="pl-name">{g.name}
                <small className="pl-muted"> · {idr(g.current_saved ?? g.current_amount ?? 0)} / {idr(g.target_amount ?? 0)}</small></span>
              <button type="button" className="pl-icon-btn"
                aria-label={`Edit savings goal ${g.name}`}
                onClick={() => setEditingGoal(g)}>
                <Icon name="pencil" size={18} /></button>
              <button type="button" className="pl-icon-btn"
                aria-label={`Delete savings goal ${g.name}`}
                onClick={() => removeGoal(g.id, g.name)}>
                <Icon name="trash" size={18} /></button>
            </div>
            <GoalBreakdown goal={g} />
            </div>
          ))}
          {(goals ?? []).length === 0 &&
            <p className="pl-muted pl-hint">No savings goals yet — create one below and link accounts.</p>}
        </div>)}
      </Card>

      <Card className="pl-form">
      {head('addCat', 'New Category')}
      {open.addCat && (<>
      <label>New category
        <input value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Transport" /></label>
      <label>Type
        <select value={catType} onChange={(e) => { setCatType(e.target.value); setCatParent(0) }}>
          <option value="EXPENSE"> Expense</option><option value="INCOME"> Income</option>
          <option value="ALLOCATION"> Allocation</option>
        </select></label>
      {catType !== 'INCOME' && (
        <label>Parent (optional)
          <select value={catParent} onChange={(e) => setCatParent(Number(e.target.value))}>
            <option value={0}>— main category —</option>
            {parentOptions.map((c) => <option key={c.id} value={c.id}>{c.name}{c.tx_type === 'ALLOCATION' ? ' ' : ''}</option>)}
          </select></label>)}
      {catType === 'ALLOCATION' && (
        <p className="pl-muted pl-hint"> Fills budget, not spending. Tap for  suggestion.</p>)}
      <button className="pl-btn pl-btn-primary pl-btn-full" disabled={busy === 'cat'} onClick={addCategory}>{busy === 'cat' ? 'Saving…' : 'Add Category'}</button>
      </>)}
      {head('addAcc', 'New Account')}
      {open.addAcc && (<>
      <label>New account
        <input value={accName} onChange={(e) => setAccName(e.target.value)} placeholder={accKind === 'LIABILITY' ? 'BCA credit card' : 'BCA'} /></label>
      <label>Kind
        <select value={accKind} onChange={(e) => {
          setAccKind(e.target.value)
          setAccSubtype(e.target.value === 'LIABILITY' ? 'CREDIT_CARD' : 'CASH')
        }}>
          <option value="ASSET"> Asset</option>
          <option value="LIABILITY"> Liability</option>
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
      <label>Location / account (optional)
        <input value={accDescription} maxLength={500}
          onChange={(e) => setAccDescription(e.target.value)}
          placeholder="e.g. Stockbit, Ajaib, BCA …" /></label>
      {accKind === 'LIABILITY' && accSubtype === 'CREDIT_CARD' && (
        <label>CC limit (Rp, optional)
          <input inputMode="numeric" value={accCreditLimit}
            onChange={(e) => setAccCreditLimit(e.target.value.replace(/\D/g, ''))}
            placeholder="e.g. 7000000 — leave blank to hide" /></label>
      )}
      <button className="pl-btn pl-btn-primary pl-btn-full" disabled={busy === 'acc'} onClick={addAccount}>{busy === 'acc' ? 'Saving…' : 'Add Account'}</button>
      </>)}
      {head('addGoal', 'New Savings Goal')}
      {open.addGoal && (<>
      <p className="pl-muted pl-hint">Linked accounts are optional; full balance of each counts. Linking marks them  reserved. One account can belong to one active goal.</p>
      <label>Goal name
        <input value={goalName} onChange={(e) => setGoalName(e.target.value)} placeholder="Emergency fund" /></label>
      <fieldset className="pl-linked-accounts">
        <legend>Linked accounts</legend>
        {activeAccounts.map((a) => (
          <label key={a.account_id} className="pl-check-row">
            <input type="checkbox"
              aria-label={`Link ${a.name} to new savings goal`}
              checked={goalAccounts.includes(a.account_id)}
              onChange={(e) => setGoalAccounts((ids) => e.target.checked
                ? [...ids, a.account_id]
                : ids.filter((id) => id !== a.account_id))} />
            <span className="pl-name">{a.name}
              <small className="pl-muted"> · {money(a.balance_as_of, a.currency)}{a.currency === 'USD' ? ' · USD' : ''}</small>
              {a.description && <small className="pl-muted pl-account-description"> {a.description}</small>}</span>
          </label>))}
        {activeAccounts.length === 0 &&
          <p className="pl-muted pl-hint">No active asset accounts.</p>}
      </fieldset>
      <label>Target amount
        <input inputMode="numeric" value={formatTargetInput(goalTarget)} onChange={(e) => setGoalTarget(e.target.value.replace(/\D/g, ''))} placeholder="Rp10.000.000" aria-label="Target amount in rupiah" /></label>
      <label>Target date (optional)
        <input type="date" value={goalDate} onChange={(e) => setGoalDate(e.target.value)} /></label>
      <button className="pl-btn pl-btn-primary pl-btn-full" disabled={busy === 'goal'} onClick={addGoal}>{busy === 'goal' ? 'Saving…' : 'Add Savings Goal'}</button>
      </>)}
      </Card>

      <Card>
        {head('about', 'ℹ About')}
        {open.about && (<div className="pl-collapse-body">
          <BrandLogoAttribution />
          <ArchitectureDiagram />
        </div>)}
      </Card>

      {editingGoal && (
        <SavingsGoalEditor initData={initData} goal={editingGoal}
          accounts={accounts} onClose={() => setEditingGoal(null)}
          onDone={onDone} />
      )}

      {editingAcc && (
        <EditorSheet label={`Edit account ${editingAcc.name}`}
          busy={!!busy} onClose={() => setEditingAcc(null)}>
            <div className="pl-sheet-head">
              <strong> Edit account</strong>
              <button type="button" className="pl-icon-btn" aria-label="Close"
                onClick={() => setEditingAcc(null)}></button>
            </div>
            <label>Account name
              <input value={editingAcc.name}
                onChange={(e) => setEditingAcc({ ...editingAcc, name: e.target.value })} /></label>
            <label>Location / account (optional)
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
              <label>CC limit (Rp, optional)
                <input value={editingAcc.creditLimit} inputMode="numeric"
                  placeholder="e.g. 7000000 — leave blank to hide"
                  onChange={(e) => setEditingAcc({ ...editingAcc, creditLimit: e.target.value })} /></label>
            )}
            {editingAcc.kind === 'ASSET' && (
              <label className="pl-check-row">
                <input type="checkbox" checked={editingAcc.reserved}
                  onChange={(e) => setEditingAcc({ ...editingAcc, reserved: e.target.checked })} />
                <span className="pl-name"> Reserved (excluded from available)</span>
              </label>)}
            <label className="pl-check-row">
              <input type="checkbox" checked={editingAcc.active}
                onChange={(e) => setEditingAcc({ ...editingAcc, active: e.target.checked })} />
              <span className="pl-name">Active</span>
            </label>
            <p className="pl-muted pl-hint">Balance and history stay unchanged.</p>
            <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
              disabled={busy === 'editacc'} onClick={saveAccEdit}>
              {busy === 'editacc' ? 'Saving…' : 'Save account'}</button>
            <button type="button" className="pl-btn pl-btn-secondary pl-btn-full"
              disabled={busy === 'editacc'}
              onClick={() => setEditingAcc(null)}>Cancel</button>
        </EditorSheet>
      )}

      {editingCat && (
        <EditorSheet label={`Edit category ${editingCat.name}`}
          busy={!!busy} onClose={() => setEditingCat(null)}>
            <div className="pl-sheet-head">
              <strong> Edit category</strong>
              <button type="button" className="pl-icon-btn" aria-label="Close"
                onClick={() => setEditingCat(null)}></button>
            </div>
            <label>Category name
              <input value={editingCat.name} maxLength={80}
                onChange={(e) => setEditingCat({ ...editingCat, name: e.target.value })} /></label>
            <label>Type
              <select value={editingCat.tx_type}
                onChange={(e) => setEditingCat({ ...editingCat,
                  tx_type: e.target.value,
                  parent: e.target.value === 'INCOME' ? 0 : editingCat.parent })}>
                <option value="EXPENSE"> Expense</option>
                <option value="INCOME"> Income</option>
                <option value="ALLOCATION"> Allocation</option>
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
                    .map((c) => <option key={c.id} value={c.id}>{c.name}{c.tx_type === 'ALLOCATION' ? ' ' : ''}</option>)}
                </select></label>)}
            <p className="pl-muted pl-hint">Rename anytime. Type/parent change is blocked when transaction or budget history exists — history stays safe.</p>
            <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
              disabled={busy === 'editcat'} onClick={saveCatEdit}>
              {busy === 'editcat' ? 'Saving…' : 'Save category'}</button>
            <button type="button" className="pl-btn pl-btn-secondary pl-btn-full"
              disabled={busy === 'editcat'}
              onClick={() => setEditingCat(null)}>Cancel</button>
        </EditorSheet>
      )}

      {editing && (
        <EditorSheet label={`Suggestion for ${editing.name}`}
          busy={!!busy} onClose={() => setEditing(null)}>
            <div className="pl-sheet-head">
              <strong> {editing.name}</strong>
              <button type="button" className="pl-icon-btn" aria-label="Close"
                onClick={() => setEditing(null)}></button>
            </div>
            <p className="pl-muted pl-hint"> Pre-selects this allocation. Optional.</p>
            <div className="pl-sheet-accounts">
              {allAccounts.map((a) => (
                <label key={a.id} className="pl-check-row">
                  <input type="checkbox" checked={draft.includes(a.id)}
                    onChange={(e) => setDraft((d) => e.target.checked
                      ? [...d, a.id] : d.filter((id) => id !== a.id))} />
                  <span className="pl-name">{a.name}</span>
                  <small className="pl-muted">{a.kind === 'LIABILITY' ? 'liability' : 'asset'}</small>
                </label>
              ))}
              {allAccounts.length === 0 &&
                <p className="pl-muted pl-hint">No accounts yet — add one below to start tracking.</p>}
            </div>
            <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
              disabled={busy === 'suggestion'} onClick={saveSuggestion}>
              {busy === 'suggestion' ? 'Saving…' : 'Save suggestion'}</button>
            <button type="button" className="pl-btn pl-btn-secondary pl-btn-full"
              disabled={busy === 'suggestion'}
              onClick={() => setEditing(null)}>Cancel</button>
        </EditorSheet>
      )}
      {accountAction && (
        <ActionSheet title={accountAction.row.name}
          subtitle={accountAction.kind === 'LIABILITY' ? 'Debt account' : 'Account'}
          onClose={() => setAccountAction(null)}
          actions={[
            { label: `Edit account ${accountAction.row.name}`,
              icon: 'pencil',
              onSelect: () => openAccEditor(
                accountAction.row, accountAction.kind) },
            { label: `Delete account ${accountAction.row.name}`,
              icon: 'trash', danger: true,
              onSelect: () => removeAccount(
                accountAction.row.account_id, accountAction.row.name) },
          ]} />
      )}
      {catAction && (
        <ActionSheet title={catAction.name}
          subtitle={catTypeLabel(catAction, !!catAction.parent_category_id)}
          onClose={() => setCatAction(null)}
          actions={[
            { label: `Edit ${catAction.parent_category_id ? 'subcategory' : 'category'} ${catAction.name}`,
              icon: 'pencil',
              onSelect: () => openCatEditor(catAction) },
            ...(catAction.tx_type === 'ALLOCATION'
              ? [{ label: `Edit suggestion for ${catAction.name}`,
                   icon: 'info' as const,
                   onSelect: () => openEditor(catAction) }]
              : []),
            { label: `Delete ${catAction.parent_category_id ? 'subcategory' : 'category'} ${catAction.name}`,
              icon: 'trash' as const, danger: true,
              onSelect: () => removeCat(catAction.id, catAction.name) },
          ]} />
      )}
      <Sheet open={pending !== null} danger
        title={pending?.title ?? ''}
        description={pending?.description}
        confirmLabel="Delete" cancelLabel="Keep"
        onCancel={() => setPending(null)}
        onConfirm={() => {
          const action = pending
          setPending(null)
          if (action) void action.run()
        }} />
    </div>
  )
}
