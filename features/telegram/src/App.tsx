import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { createBudgetPeriod, deleteBudgetPeriod, deleteCategory, deleteSavingsGoal, deleteTransaction, getMiniAppSummary, setBudgetConfig, setBudgetPlan, setOverallLimit, SESSION_EXPIRED_MESSAGE, type BudgetHealth, type CalendarTx, type MiniAppSummary, type RecurringOccurrence } from './api'
import { clearOverallDraft, clearPlanDraft, getOverallDraft, getPlanDraft, periodDraftKey, planDraftCategoryIds, saveOverallDraft } from './budgetDrafts'
import { getTelegramWebApp } from './telegram'
import { applyTheme, getStoredTheme, initTheme, persistTheme, type Theme } from './theme'
import AddForm, { type EditInitial } from './AddForm'
import { editInitialFromTx } from './editTx'
import SavingsGoalEditor from './SavingsGoalEditor'
import GoalBreakdown from './GoalBreakdown'
import { useToast } from './toast'
import { idr, idrRaw, useMasked } from './privacy'
import RecentHistory from './RecentHistory'
import ReimbursementPanel, { toSourceAccounts } from './Reimbursement'
import Shell, { type Page } from './Shell'
import HomeScreen from './screens/Home'
import BudgetScreen from './screens/Budget'
import { Collapsible, errText, fmtDate, loadUiState, periodLabel, saveUiState, type Tab } from './ui-shared'
import { Bar, Button, Card, Sheet } from './components'
import { planningBudgets, selectedBudgetFrom } from './budgetSelect'
import { SegmentedTabs } from './components/core'

// Phase 4: rarely-opened screens code-split out of the initial chunk,
// prefetched on idle so navigation stays instant.
const loadSettings = () => import('./Settings')
const loadDividend = () => import('./DividendCard')
const Settings = lazy(loadSettings)
const DividendCard = lazy(loadDividend)
// Phase D: Insights charts lazy only — not prefetched, so the
// initial chunk stays at the V2.2 baseline until first opened.
const Insights = lazy(() => import('./screens/Insights'))
// UI v2 Fase 3: Budget sub-tab screens, lazy like Insights.
const InsightV2 = lazy(() => import('./screens/insight-v2'))
const UtilizationV2 = lazy(() => import('./screens/utilization-v2'))
type BudgetSub = 'budget' | 'insight' | 'utilization'
const ScreenFallback = (
  <div className="pl-state" role="status" aria-busy="true">Loading…</div>
)

export default function App() {
  const toast = useToast()
  const [data, setData] = useState<MiniAppSummary | null>(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>('home')
  const [edit, setEdit] = useState<{ id: number; initial: EditInitial } | null>(null)
  // G5: delete-transaction confirmation via Sheet (was native
  // confirm()); removeTx resolves false on cancel so RecentHistory
  // keeps its page, true only after the delete actually succeeds.
  const [pendingDelete, setPendingDelete] = useState<{
    id: number; label: string; amount: number; refresh: boolean
    resolve: (done: boolean) => void
  } | null>(null)
  // G6: Budget confirmations via Sheet (was native confirm()).
  const [pendingAction, setPendingAction] = useState<{
    title: string; description: string; confirmLabel: string
    cancelLabel: string; danger?: boolean; run: () => Promise<void>
  } | null>(null)
  const [addDate, setAddDate] = useState<string | null>(null)
  const [payInitial, setPayInitial] = useState<EditInitial | null>(null)
  const [initData, setInitData] = useState('')
  const [ceilingEdit, setCeilingEdit] = useState<{ id: number; value: string } | null>(null)
  const [busy, setBusy] = useState('')
  const [safeOpen, setSafeOpen] = useState(false)
  const [expandedParent, setExpandedParent] = useState<number | null>(() => {
    try { const v = sessionStorage.getItem('pl-ui-expanded-parent'); return v ? Number(v) : null }
    catch { return null }
  })
  useEffect(() => {
    try {
      if (expandedParent === null) sessionStorage.removeItem('pl-ui-expanded-parent')
      else sessionStorage.setItem('pl-ui-expanded-parent', String(expandedParent))
    } catch { /* private mode */ }
  }, [expandedParent])
  const [allocEdit, setAllocEdit] = useState<Record<number, string>>({})
  const [cycleType, setCycleType] = useState('CALENDAR_MONTH')
  const [anchor, setAnchor] = useState('25')
  const [overall, setOverall] = useState('')
  const [selectedPeriodId, setSelectedPeriodId] = useState<number | null>(null)
  const [openCards, setOpenCards] = useState<Record<string, boolean>>(() =>
    loadUiState('cards', {
      accounts: false, liabilities: false, monthly: false, goals: false, allocation: false, recent: true, cycle: false, budgetCategories: false,
    }))
  const toggleCard = (k: string) =>
    setOpenCards((s) => { const next = { ...s, [k]: !s[k] }; saveUiState('cards', next); return next })
  // Categories open/close remembered per budget period for this session,
  // so a manual close is respected and switching period can auto-open.
  const [categoriesManualOpen, setCategoriesManualOpen] =
    useState<Record<string, boolean>>(() => loadUiState('budget-categories', {}))
  const setCategoriesOpen = (periodKey: string, open: boolean) =>
    setCategoriesManualOpen((m) => {
      const next = { ...m, [periodKey]: open }
      saveUiState('budget-categories', next)
      return next
    })
  const [theme, setTheme] = useState<Theme>(() => initTheme())
  const masked = useMasked()
  const [recurringAddSignal, setRecurringAddSignal] = useState(0)
  // Recent history intent: center Add collapses it (form first, no
  // long scroll); Transactions tab opens it. Signal re-applies the
  // intent when already on the tab.
  const [recentStartOpen, setRecentStartOpen] = useState(false)
  const [recentOpenSignal, setRecentOpenSignal] = useState(0)
  const showTransactions = (recentOpen: boolean) => {
    setRecentStartOpen(recentOpen)
    setRecentOpenSignal((n) => n + 1)
    setPage('ledger')
    setTab('transactions')
  }
  const [recurringPrefill, setRecurringPrefill] = useState<string | null>(null)
  const [reimbOpen, setReimbOpen] = useState(false)
  const [insightsOpen, setInsightsOpen] = useState(false)
  const [budgetSub, setBudgetSub] = useState<BudgetSub>('budget')
  // Two-page feel (Alex, 22 Dec 2026): tapping the Pocket Ledger
  // title swaps to the Dividend page and back. Only reachable
  // when the summary carries dividend data (DEVTEST today;
  // Production summary dividend=null, title stays plain text).
  const [page, setPage] = useState<Page>('ledger')
  const [editingGoal, setEditingGoal] = useState<MiniAppSummary['goals'][number] | null>(null)
  const [planDraftNotice, setPlanDraftNotice] = useState('')
  const [overallDraftNotice, setOverallDraftNotice] = useState('')
  const draftToastShown = useRef<Set<string>>(new Set())

  useEffect(() => { applyTheme(theme) }, [theme])
  useEffect(() => {
    const idle = window.requestIdleCallback
      ?? ((cb: () => void) => window.setTimeout(cb, 1500))
    const id = idle(() => { void loadSettings(); void loadDividend() })
    return () => window.cancelIdleCallback?.(id as number)
  }, [])

  function toggleTheme() {
    const next: Theme = theme === 'dark' ? 'light' : 'dark'
    persistTheme(next)
    setTheme(next)
  }

  useEffect(() => {
    const webApp = getTelegramWebApp()
    if (webApp) {
      webApp.ready()
      webApp.expand()
      // Default scheme comes from Telegram; a manual sun/moon choice is
      // stored and wins. Text/muted/accent tokens are ours (styles.css)
      // so contrast stays >= 4.5:1 in both themes; Telegram hint_color
      // is too faint to read on cards.
      const onThemeChanged = () => {
        if (!getStoredTheme()) setTheme(webApp.colorScheme)
      }
      webApp.onEvent?.('themeChanged', onThemeChanged)
    }
    const initData = webApp?.initData ?? ''
    setInitData(initData)
    if (!initData) {
      setError('Open this Mini App from inside Telegram.')
      return
    }
    load(initData)
  }, [])

  const selectedBudget = (d: MiniAppSummary | null,
    preferPeriodId?: number | null): BudgetHealth | null =>
    selectedBudgetFrom(d, preferPeriodId ?? selectedPeriodId)
  const envOf = (d: MiniAppSummary | null) => d?.environment ?? 'test'

  function applyOverall(b: BudgetHealth, env: string) {
    const draft = getOverallDraft(env, periodDraftKey(b.period))
    if (draft && draft.value !== String(b.period.overall_limit || '')) {
      setOverall(draft.value)
      setOverallDraftNotice(
        'Draft restored — tap Save Budget Config.')
    } else {
      setOverall(String(b.period.overall_limit || ''))
      setOverallDraftNotice('')
    }
  }

  function notifyPlanDrafts(b: BudgetHealth, env: string) {
    const key = periodDraftKey(b.period)
    const differing = planDraftCategoryIds(env, key).filter((catId) => {
      const parent = b.parents.find((x) => x.id === catId)
      const draft = getPlanDraft(env, key, catId)
      if (!parent || !draft) return false
      if (draft.ceiling !== String(parent.ceiling || '')) return true
      return (parent.children ?? []).some(
        (c) => (draft.allocations[String(c.id)] ?? '') !== String(c.allocated || ''))
    })
    const toastKey = `${env}:${key}`
    if (differing.length > 0 && !draftToastShown.current.has(toastKey)) {
      draftToastShown.current.add(toastKey)
      toast.info(
        `Draft restored for ${differing.length} ` +
        `${differing.length === 1 ? 'category' : 'categories'} in this period — ` +
        'not saved yet — tap Save per category.')
    }
  }

  function pickPeriod(b: BudgetHealth) {
    setSelectedPeriodId(b.period.id ?? null)
    applyOverall(b, envOf(data))
    notifyPlanDrafts(b, envOf(data))
    setExpandedParent(null); setCeilingEdit(null); setPlanDraftNotice('')
  }

  // Auto-open Categories while a period has no ceilings yet (setup), so
  // the number inputs are never hidden behind a closed section. A manual
  // close for that period is recorded and respected; latching the open
  // state also keeps the list open after the first ceiling is saved.
  useEffect(() => {
    const sel = data ? selectedBudget(data) : null
    if (!sel) return
    const filled = sel.parents.filter((b) => b.ceiling > 0).length
    const key = periodDraftKey(sel.period)
    if (filled === 0 && categoriesManualOpen[key] === undefined) {
      setCategoriesOpen(key, true)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, selectedPeriodId, categoriesManualOpen])

  function load(id: string, preferPeriodId?: number | null) {
    getMiniAppSummary(id).then((d) => { setData(d)
      if (d.budget_config) { setCycleType(d.budget_config.cycle_type)
        if (d.budget_config.payday_anchor) setAnchor(String(d.budget_config.payday_anchor)) }
      const sel = selectedBudget(d, preferPeriodId)
      if (sel) { setSelectedPeriodId(sel.period.id ?? null)
        applyOverall(sel, envOf(d))
        notifyPlanDrafts(sel, envOf(d))
        // Restore the expanded category's edit panel after a session
        // reload, preferring an unsaved local draft over server values.
        const openParent = sel.parents.find((b) => b.id === expandedParent)
        if (openParent) {
          const draft = getPlanDraft(envOf(d), periodDraftKey(sel.period), openParent.id)
          setCeilingEdit({ id: openParent.id,
            value: draft ? draft.ceiling
              : (openParent.ceiling ? String(openParent.ceiling) : '') })
          setAllocEdit(Object.fromEntries(
            (openParent.children ?? []).map((c) => [c.id,
              draft ? (draft.allocations[String(c.id)] ?? '')
                : (c.allocated ? String(c.allocated) : '')])))
          if (draft) setPlanDraftNotice(
            `Draft ${openParent.name} restored — tap Save.`)
        } }
    })
      .catch((e: unknown) => { const m = errText(e, 'Pocket Ledger unavailable'); setError(m);
        toast.error(m === SESSION_EXPIRED_MESSAGE ? m
          : `Failed to load Pocket Ledger: ${m}. Check your connection and reopen the Mini App.`) })
  }

  const saveError = (prefix: string, e: unknown, suffix: string) => {
    const m = errText(e, 'unknown error')
    return m === SESSION_EXPIRED_MESSAGE ? m : `${prefix}: ${m} ${suffix}`
  }

  async function savePlan(b: NonNullable<MiniAppSummary['budget']>['parents'][number]) {
    if (!ceilingEdit || ceilingEdit.id !== b.id || busy) return
    const ceiling = Number(ceilingEdit.value.replace(/\D/g, '')) || 0
    const allocations = Object.fromEntries(
      (b.children ?? []).map((c) =>
        [c.id, Number(String(allocEdit[c.id] ?? '').replace(/\D/g, '')) || 0]))
    const total = Object.values(allocations).reduce((a, v) => a + v, 0)
    const per = selectedBudget(data)?.period
    // Auto ceiling: filled subcategories lock the ceiling to their
    // total; a manual ceiling only applies when every subcategory
    // is 0 (backend enforces the same rule).
    const ceilingAuto = total > 0
    const effectiveCeiling = ceilingAuto ? total : ceiling
    setBusy('plan')
    try {
      const r = await setBudgetPlan(initData, b.id, effectiveCeiling, allocations, per?.id ?? null)
      clearPlanDraft(envOf(data), periodDraftKey(per), b.id)
      setPlanDraftNotice('')
      const savedCeiling = typeof r?.ceiling === 'number' ? r.ceiling : effectiveCeiling
      const savedAuto = typeof r?.ceiling_auto === 'boolean' ? r.ceiling_auto : ceilingAuto
      toast.success(savedAuto
        ? `Ceiling ${b.name} ${idrRaw(savedCeiling)} set from subcategory allocations${per ? ` for period ${periodLabel(per)}` : ''}.`
        : savedCeiling > 0
          ? `Ceiling ${b.name} ${idrRaw(savedCeiling)} saved${total > 0 ? ` with subcategory allocations ${idrRaw(total)}` : ''}${per ? ` for period ${periodLabel(per)}` : ''}.`
          : `Ceiling ${b.name} removed${per ? ` for period ${periodLabel(per)}` : ''} — no budget limit for this category now.`)
      // Panel stays open so the saved values are visible; load()
      // refreshes the inputs from the server copy.
      load(initData)
    } catch (e) {
      toast.error(saveError(`Failed to save ${b.name} budget`, e,
        'Nothing was saved; your input is kept — fix it and tap Save again.'))
    } finally { setBusy('') }
  }

  async function createPeriod(action: 'current' | 'next') {
    if (busy) return
    const planning = data?.budget_planning
    const label = action === 'next'
      ? (planning?.next_start_date && planning?.next_end_date
        ? `${fmtDate(planning.next_start_date)} → ${fmtDate(planning.next_end_date)}`
        : 'the next cycle')
      : (planning?.active_start_date && planning?.active_end_date
        ? `${fmtDate(planning.active_start_date)} → ${fmtDate(planning.active_end_date)}`
        : 'the active period')
    setPendingAction({
      title: action === 'next'
        ? `Create the next payday cycle ${label}?`
        : `Create the active budget period ${label}?`,
      description: action === 'next'
        ? 'Category ceilings will be copied from the latest period.'
        : 'Existing periods and their overall limits stay unchanged.',
      confirmLabel: action === 'next' ? 'Create cycle' : 'Create period',
      cancelLabel: 'Cancel',
      run: () => doCreatePeriod(action, label),
    })
  }

  async function doCreatePeriod(action: 'current' | 'next', label: string) {
    if (busy) return
    setBusy('period')
    try {
      const r = await createBudgetPeriod(initData, action) as { id?: number }
      toast.success(action === 'next'
        ? `Next budget period ${label} created with ceilings copied. It is selected below so you can edit its ceilings.`
        : `Active budget period ${label} created. Set its overall limit and category ceilings below.`)
      load(initData, r?.id ?? null)
    } catch (e) {
      toast.error(saveError('Failed to create budget period', e, ''))
    } finally { setBusy('') }
  }

  function toggleParent(b: NonNullable<MiniAppSummary['budget']>['parents'][number]) {
    if (expandedParent === b.id) {
      setExpandedParent(null); setCeilingEdit(null); setPlanDraftNotice(''); return
    }
    setExpandedParent(b.id)
    const sel = selectedBudget(data)
    const draft = getPlanDraft(envOf(data), periodDraftKey(sel?.period), b.id)
    setCeilingEdit({ id: b.id,
      value: draft ? draft.ceiling : (b.ceiling ? String(b.ceiling) : '') })
    setAllocEdit(Object.fromEntries(
      (b.children ?? []).map((c) => [c.id,
        draft ? (draft.allocations[String(c.id)] ?? '')
          : (c.allocated ? String(c.allocated) : '')])))
    const differs = draft && (draft.ceiling !== String(b.ceiling || '')
      || (b.children ?? []).some(
        (c) => (draft.allocations[String(c.id)] ?? '') !== String(c.allocated || '')))
    setPlanDraftNotice(differs
      ? `Draft ${b.name} restored — tap Save.`
      : '')
  }

  function removeCategory(id: number, name: string) {
    if (busy) return
    setPendingAction({
      title: `Delete category "${name}"?`,
      description: 'If never used: permanently deleted. If it has transactions/budget/subcategories: deactivated (hidden), history stays safe.',
      confirmLabel: 'Delete', cancelLabel: 'Keep', danger: true,
      run: () => doRemoveCategory(id, name),
    })
  }

  async function doRemoveCategory(id: number, name: string) {
    if (busy) return
    setBusy(`delcat-${id}`)
    try {
      const r = await deleteCategory(initData, id)
      toast.success(r.deleted
        ? `Category ${name} deleted.`
        : `Category ${name} deactivated (it has history, so it is hidden instead of deleted).`)
      setExpandedParent(null); setCeilingEdit(null)
      load(initData)
    } catch (e) {
      toast.error(saveError(`Failed to delete category ${name}`, e, ''))
    } finally { setBusy('') }
  }


  const liabilities = (data?.position.liability_accounts ?? []).filter((l) => l.active !== false)
  // Full CRUD from calendar (Alex 15 Dec 2026): tap a transaction in
  // the calendar date panel (or Recent list) -> edit form prefilled;
  // delete with confirmation. Edit saves as create-new + delete-old
  // via AddForm onSaved, so balances/allocation actuals recompute.
  const openEditTx = (tx: CalendarTx, date: string) => {
    const liabilityIds = new Set(liabilities.map((l) => l.account_id))
    setAddDate(null)
    setEdit({ id: tx.id, initial: editInitialFromTx(
      tx, date, liabilityIds,
      data?.position.asset_accounts[0]?.account_id ?? 0) })
    setTab('transactions')
  }
  const removeTx = (id: number, label: string, amount: number,
                    refresh = true): Promise<boolean> =>
    new Promise((resolve) => {
      setPendingDelete({ id, label, amount, refresh, resolve })
    })

  async function confirmRemoveTx() {
    const pending = pendingDelete
    if (!pending) return
    setPendingDelete(null)
    try {
      await deleteTransaction(initData, pending.id)
      toast.success(`Transaction ${pending.label} ${idrRaw(Math.abs(pending.amount))} deleted. Balances reverted.`)
      setEdit(null)
      if (pending.refresh) load(initData)
      pending.resolve(true)
    } catch (e) {
      toast.error(`Failed to delete transaction ${pending.label}: ${errText(e, 'unknown error')}. Nothing was deleted.`)
      pending.resolve(false)
    }
  }

  function removeGoal(id: number, name: string) {
    if (busy) return
    setPendingAction({
      title: `Delete savings goal "${name}"?`,
      description: 'If it is empty (no allocations and no linked-account history): permanently deleted. If it has history: deactivated (hidden). Account balance, reserved status and transactions stay unchanged.',
      confirmLabel: 'Delete', cancelLabel: 'Keep', danger: true,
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
        : `Savings goal ${name} deactivated (it has history, so it is hidden instead of deleted). Account balance and reserved status unchanged.`)
      load(initData)
    } catch (e) {
      toast.error(saveError(`Failed to delete savings goal ${name}`, e, ''))
    } finally { setBusy('') }
  }

  const goalsCard = data && data.goals.length > 0 && (
    <Collapsible title="🎯 Savings Goals" open={openCards.goals ?? false}
      onToggle={() => toggleCard('goals')}
      summary={<>{data.goals.length} goal{data.goals.length === 1 ? '' : 's'} · saved {idr(data.goals.reduce((a, g) => a + (g.current_saved ?? g.current_amount ?? 0), 0))}{data.goals.some((g) => g.target_amount) ? <> / {idr(data.goals.reduce((a, g) => a + (g.target_amount ?? 0), 0))}</> : null}</>}>
      {data.goals.map((g) => {
        const current = g.current_saved ?? g.current_amount ?? 0
        const pct = g.target_amount
          ? Math.min(100, (current / g.target_amount) * 100) : 0
        return (
          <div key={g.id} className="pl-grid-block">
            <div className="pl-grid-row pl-goal-row pl-goal-row-home">
              <span className="pl-name">{g.name}</span>
              <strong className="pl-amt">{idr(current)}
                {g.target_amount ? <span className="pl-muted"> / {idr(g.target_amount)}</span> : ''}</strong>
              <button type="button" className="pl-icon-btn"
                aria-label={`Edit savings goal ${g.name}`}
                onClick={() => setEditingGoal(g)}>✏️</button>
              <button type="button" className="pl-icon-btn"
                aria-label={`Delete savings goal ${g.name}`}
                onClick={() => removeGoal(g.id, g.name)}>🗑️</button>
            </div>
            <GoalBreakdown goal={g} />
            {g.target_amount ? (
              <Bar value={current} max={g.target_amount ?? 0}
                label={`${g.name} progress`} />
            ) : null}
          </div>
        )
      })}
    </Collapsible>
  )

  const allocationRows = (data?.budget?.parents ?? []).flatMap((b) => [
    ...(b.tx_type === 'ALLOCATION'
      ? [{ id: b.id, name: b.name, actual: b.allocation_actual ?? b.actual,
           planned: b.ceiling }]
      : []),
    ...(b.children ?? [])
      .filter((c) => c.tx_type === 'ALLOCATION')
      .map((c) => ({ id: c.id, name: `${b.name} / ${c.name}`,
                     actual: c.actual, planned: c.allocated })),
  ]).filter((r) => r.planned > 0 || r.actual !== 0)
  const allocationCard = allocationRows.length > 0 && (
    <Collapsible title="🟣 Allocation" open={openCards.allocation ?? false}
      onToggle={() => toggleCard('allocation')}
      summary={<>filled {idr(allocationRows.reduce((a, r) => a + r.actual, 0))}{allocationRows.some((r) => r.planned > 0) ? <> / {idr(allocationRows.reduce((a, r) => a + r.planned, 0))}</> : null} · not spending</>}>
      {allocationRows.map((r) => {
        const pct = r.planned > 0
          ? Math.min(100, Math.max(0, (r.actual / r.planned) * 100)) : 0
        return (
          <div key={r.id} className="pl-grid-block">
            <div className="pl-grid-row">
              <span className="pl-name">🟣 {r.name}</span>
              <strong className="pl-amt">{idr(r.actual)}
                {r.planned > 0
                  ? <span className="pl-muted"> / {idr(r.planned)}</span>
                  : <span className="pl-muted"> · no budget</span>}</strong>
            </div>
            {r.planned > 0 && (
              <Bar value={r.actual} max={r.planned}
                label={`${r.name} allocation progress`} />
            )}
          </div>
        )
      })}
      <p className="pl-muted pl-hint">Tagged transfers/repayments fill this. Not spending.</p>
    </Collapsible>
  )

  async function saveBudgetConfig() {
    if (busy) return
    const per = selectedBudget(data)?.period
    const limit = Number(overall) || 0
    if (cycleType === 'PAYDAY' && !(Number(anchor) >= 1 && Number(anchor) <= 28)) {
      toast.error('Failed: payday date must be between 1 and 28. Fix the date and tap Save Budget Config again. Nothing was saved.')
      return
    }
    setBusy('config')
    try { await setBudgetConfig(initData, cycleType,
        cycleType === 'PAYDAY' ? Number(anchor) : null)
      await setOverallLimit(initData, limit, per?.id ?? null)
      clearOverallDraft(envOf(data), periodDraftKey(per))
      setOverallDraftNotice('')
      toast.success(`Budget config saved: ${cycleType === 'PAYDAY' ? `payday on day ${anchor}` : 'calendar month'} cycle (applies from the next period), overall limit ${limit > 0 ? idrRaw(limit) : 'none'}${per ? ` for period ${periodLabel(per)}` : ''}.`)
      load(initData)
    } catch (e) {
      toast.error(saveError('Failed to save budget config', e,
        'Your input is kept — fix it and try again.'))
    } finally { setBusy('') }
  }

  function deletePeriod(bp: NonNullable<MiniAppSummary['budget_periods']>[number]) {
    if (busy) return
    setPendingAction({
      title: `Delete budget period ${bp.start_date} → ${bp.end_date}?`,
      description: 'Its ceilings/allocations go too. Periods with transactions are rejected.',
      confirmLabel: 'Delete', cancelLabel: 'Keep', danger: true,
      run: () => doDeletePeriod(bp),
    })
  }

  async function doDeletePeriod(bp: NonNullable<MiniAppSummary['budget_periods']>[number]) {
    if (busy) return
    setBusy(`delperiod-${bp.id}`)
    try { await deleteBudgetPeriod(initData, bp.id)
      toast.success(`Budget period ${fmtDate(bp.start_date)} → ${fmtDate(bp.end_date)} deleted, including its ceilings and allocations.`)
      load(initData)
    } catch (e) { toast.error(`Failed to delete budget period ${fmtDate(bp.start_date)} → ${fmtDate(bp.end_date)}: ${errText(e, 'unknown error')}`) }
    finally { setBusy('') }
  }

  return (
    <Shell hasDividend={!!data?.dividend}
      isProduction={data?.environment === 'production'}
      page={page} masked={masked} theme={theme} tab={tab}
      onTogglePage={() => {
        setReimbOpen(false); setInsightsOpen(false)
        setPage((v) => v === 'dividend' ? 'ledger' : 'dividend')
      }}
      onSelectPage={(p) => {
        if (p === 'dividend') { setReimbOpen(false); setInsightsOpen(false) }
        setPage(p)
      }}
      onToggleTheme={toggleTheme}
      onSelectTab={(t) => {
        setReimbOpen(false); setInsightsOpen(false); setPage('ledger')
        if (t === 'transactions') showTransactions(true); else setTab(t)
      }}
      onAdd={() => { setEdit(null); setPayInitial(null); showTransactions(false) }}>
      <section className="pl-content" aria-live="polite">
        {error && (<div className="pl-state pl-state-error" role="alert">
          <p>{error}</p>
          {initData && <button type="button" className="pl-btn pl-btn-secondary"
            onClick={() => { setError(''); load(initData) }}>↻ Retry</button>}
        </div>)}
        {!error && !data && <div className="pl-state" role="status" aria-busy="true">Loading…</div>}
        {data && (
          <div className={`pl-tabpane pl-tabpane-${page === 'dividend' ? 'dividend' : tab}`} key={`${page}-${tab}`}>
            {page === 'dividend' && data.dividend && (<>
              <button type="button" className="pl-btn pl-btn-secondary pl-page-back"
                onClick={() => setPage('ledger')}>
                ⬅️ Pocket Ledger</button>
              <Suspense fallback={ScreenFallback}>
              <DividendCard initData={initData}
                dividend={data.dividend}
                isTest={data.environment !== 'production'}
                onChanged={() => load(initData)} />
              </Suspense>
            </>)}
            {page === 'ledger' && tab === 'home' && reimbOpen && (
              <ReimbursementPanel initData={initData}
                sources={toSourceAccounts(
                  data.position.asset_accounts, liabilities)}
                liquidTotal={data.position.available_balance}
                onBack={() => setReimbOpen(false)}
                onChanged={() => load(initData)} />
            )}
            {page === 'ledger' && tab === 'home' && insightsOpen && !reimbOpen && (
              <Suspense fallback={ScreenFallback}>
              <Insights data={data} initData={initData}
                activeBudget={planningBudgets(data)
                  .find((b) => b.period.is_current) ?? null}
                onBack={() => setInsightsOpen(false)} />
              </Suspense>
            )}
            {page === 'ledger' && tab === 'home' && !reimbOpen && !insightsOpen && (
              <HomeScreen data={data} liabilities={liabilities}
                initData={initData}
                activeBudget={planningBudgets(data)
                  .find((b) => b.period.is_current) ?? null}
                openCards={openCards} toggleCard={toggleCard}
                safeOpen={safeOpen} setSafeOpen={setSafeOpen}
                recurringAddSignal={recurringAddSignal}
                recurringPrefill={recurringPrefill}
                allocationCard={allocationCard} goalsCard={goalsCard}
                onOpenReimburse={() => setReimbOpen(true)}
                onOpenInsights={() => setInsightsOpen(true)}
                onOpenBudgetTab={() => setTab('budget')}
                onOpenBudgetSetup={(periodId, categoryId) => {
                  const target = planningBudgets(data).find(
                    (b) => b.period.id === periodId)
                  if (target) {
                    pickPeriod(target)
                    setCategoriesOpen(periodDraftKey(target.period), true)
                    const parent = target.parents.find(
                      (b) => b.id === categoryId)
                    if (parent) {
                      // Expand the first missing ceiling in the
                      // TARGET period (toggleParent would read the
                      // previously selected period's draft).
                      const draft = getPlanDraft(envOf(data),
                        periodDraftKey(target.period), parent.id)
                      setExpandedParent(parent.id)
                      setCeilingEdit({ id: parent.id,
                        value: draft ? draft.ceiling
                          : (parent.ceiling ? String(parent.ceiling) : '') })
                      setAllocEdit(Object.fromEntries(
                        (parent.children ?? []).map((c) => [c.id,
                          draft ? (draft.allocations[String(c.id)] ?? '')
                            : (c.allocated ? String(c.allocated) : '')])))
                    }
                  }
                  setTab('budget')
                }}
                onOpenAccounts={() => {
                  try {
                    const raw = sessionStorage.getItem('pl-ui-settings')
                    const cur = raw ? JSON.parse(raw) : {}
                    sessionStorage.setItem('pl-ui-settings',
                      JSON.stringify({ ...cur, accounts: true }))
                  } catch { /* private mode */ }
                  setTab('settings')
                }}
                onOpenRecurring={(prefill) => {
                  setRecurringPrefill(prefill)
                  setRecurringAddSignal((n) => n + 1)
                }}
                onRecurringDone={() => load(initData)}
                onPayObligation={(occ: RecurringOccurrence) => {
                  setEdit(null); setAddDate(null)
                  setPayInitial({
                    type: occ.pay_type,
                    amount: occ.remaining_amount,
                    accountId: data.position.asset_accounts[0]?.account_id ?? 0,
                    toAccountId: occ.account_id ?? undefined,
                    categoryId: occ.category_id ?? undefined,
                    description: occ.name,
                    date: data.recurring?.today ?? new Date().toISOString().slice(0, 10),
                    recurringObligationId: occ.obligation_id,
                    recurringDueDate: occ.date,
                    prefill: true,
                  })
                  setTab('transactions')
                }}
                onAddTransaction={() => {
                  setEdit(null); setAddDate(null); setPayInitial(null)
                  setTab('transactions')
                }}
                onEditTransaction={openEditTx}
                onAddOnDate={(d) => {
                  setEdit(null); setPayInitial(null); setAddDate(d); setTab('transactions')
                }} />
            )}

            {page === 'ledger' && tab === 'transactions' && (
              <Card>
                <h2 className="pl-card-title">{edit ? `✏️ Edit Transaction #${edit.id}` : '➕ Add Transaction'}</h2>
                <AddForm key={edit ? `edit-${edit.id}` : payInitial ? `pay-${payInitial.recurringObligationId}-${payInitial.recurringDueDate}` : `add-${addDate ?? 'today'}`} initData={initData}
                  accounts={data.position.asset_accounts.filter((a) => a.currency !== 'USD')}
                  liabilities={liabilities}
                  balance={data.position.available_balance}
                  netWorth={data.position.tracked_net_worth}
                  budgetParents={data.budget?.parents ?? []}
                  initial={edit?.initial ?? payInitial ?? (addDate ? {
                    type: 'EXPENSE', amount: 0,
                    accountId: data.position.asset_accounts[0]?.account_id ?? 0,
                    date: addDate,
                  } : undefined)}
                  onSaved={edit ? async () => { await deleteTransaction(initData, edit.id); setEdit(null); setTab('home') } : undefined}
                  onDone={() => load(initData)} />
                {edit && (<>
                  <Button variant="secondary" className="pl-btn-full" onClick={() => { setEdit(null); setTab('home') }}>
                    ✖️ Cancel edit
                  </Button>
                  <Button variant="danger" className="pl-btn-full"
                    onClick={() => removeTx(edit.id,
                      edit.initial.description || `Transaction #${edit.id}`,
                      edit.initial.amount)}>
                    Delete transaction
                  </Button>
                </>)}
                {!edit && (
                  <RecentHistory initData={initData}
                    initialItems={data.recent}
                    initialTotal={data.recent_total ?? data.recent.length}
                    startOpen={recentStartOpen}
                    openSignal={recentOpenSignal}
                    onEdit={(tx, amt) => openEditTx({
                      id: tx.id, tx_type: tx.tx_type,
                      description: tx.description || tx.tx_type,
                      raw_description: tx.description ?? '',
                      amount: amt, category_id: tx.category_id,
                      category_name: null,
                      allocation_category_id:
                        tx.allocation_category_id ?? null,
                      movements: tx.movements,
                    }, tx.tx_date)}
                    onDelete={(tx, amt) => removeTx(
                      tx.id, tx.description || tx.tx_type, amt, false)}
                    onRefresh={() => load(initData)} />
                )}
              </Card>
            )}


            {page === 'ledger' && tab === 'budget' && (<>
              <div className="pl2-budget-subtabs">
                <SegmentedTabs label="Budget sections" value={budgetSub}
                  onChange={setBudgetSub}
                  options={[
                    { id: 'budget', label: 'Budget' },
                    { id: 'insight', label: 'Insight' },
                    { id: 'utilization', label: 'Utilization' },
                  ]} />
              </div>
              {budgetSub === 'insight' && (
                <Suspense fallback={ScreenFallback}>
                  <InsightV2 initData={initData} />
                </Suspense>
              )}
              {budgetSub === 'utilization' && (
                <Suspense fallback={ScreenFallback}>
                  <UtilizationV2 data={data} budget={selectedBudget(data)} />
                </Suspense>
              )}
              {budgetSub === 'budget' && (
              <BudgetScreen data={data} budgets={planningBudgets(data)}
                sel={selectedBudget(data)} env={envOf(data)} busy={busy}
                categoriesManualOpen={categoriesManualOpen}
                setCategoriesOpen={setCategoriesOpen}
                openCards={openCards} toggleCard={toggleCard}
                expandedParent={expandedParent}
                ceilingEdit={ceilingEdit} setCeilingEdit={setCeilingEdit}
                allocEdit={allocEdit} setAllocEdit={setAllocEdit}
                planDraftNotice={planDraftNotice}
                setPlanDraftNotice={setPlanDraftNotice}
                cycleType={cycleType} setCycleType={setCycleType}
                anchor={anchor} setAnchor={setAnchor}
                overall={overall} setOverall={setOverall}
                overallDraftNotice={overallDraftNotice}
                setOverallDraftNotice={setOverallDraftNotice}
                goalsCard={goalsCard}
                pickPeriod={pickPeriod} createPeriod={createPeriod}
                toggleParent={toggleParent} removeCategory={removeCategory}
                savePlan={savePlan} onSaveBudgetConfig={saveBudgetConfig}
                onDeletePeriod={deletePeriod} />
              )}
            </>)}

            {page === 'ledger' && tab === 'settings' && (
              <Suspense fallback={ScreenFallback}>
              <Settings initData={initData} accounts={data.position.asset_accounts}
                liabilities={liabilities} goals={data.goals}
                onDone={() => load(initData)} />
              </Suspense>
            )}
          </div>
        )}
      </section>

      {editingGoal && data && (
        <SavingsGoalEditor initData={initData} goal={editingGoal}
          accounts={data.position.asset_accounts}
          onClose={() => setEditingGoal(null)}
          onDone={() => load(initData)} />
      )}
      <Sheet open={pendingDelete !== null} danger
        title={pendingDelete
          ? `Delete transaction "${pendingDelete.label}" (${idrRaw(Math.abs(pendingDelete.amount))})?`
          : ''}
        description="Balances and allocation actuals will revert."
        confirmLabel="Delete" cancelLabel="Keep"
        onCancel={() => {
          pendingDelete?.resolve(false); setPendingDelete(null)
        }}
        onConfirm={confirmRemoveTx} />
      <Sheet open={pendingAction !== null}
        danger={pendingAction?.danger}
        title={pendingAction?.title ?? ''}
        description={pendingAction?.description}
        confirmLabel={pendingAction?.confirmLabel ?? ''}
        cancelLabel={pendingAction?.cancelLabel ?? 'Cancel'}
        onCancel={() => setPendingAction(null)}
        onConfirm={() => {
          const action = pendingAction
          setPendingAction(null)
          if (action) void action.run()
        }} />
    </Shell>
  )
}
