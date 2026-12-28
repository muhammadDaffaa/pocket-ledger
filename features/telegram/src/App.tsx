import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createBudgetPeriod, deleteBudgetPeriod, deleteCategory, deleteSavingsGoal, deleteTransaction, getMiniAppSummary, setBudgetConfig, setBudgetPlan, setOverallLimit, SESSION_EXPIRED_MESSAGE, type BudgetHealth, type CalendarTx, type MiniAppSummary, type RecurringOccurrence } from './api'
import { clearOverallDraft, clearPlanDraft, getOverallDraft, getPlanDraft, periodDraftKey, planDraftCategoryIds, saveOverallDraft, savePlanDraft } from './budgetDrafts'
import { getTelegramWebApp } from './telegram'
import { applyTheme, getStoredTheme, initTheme, persistTheme, type Theme } from './theme'
import AddForm, { type EditInitial } from './AddForm'
import { editInitialFromTx } from './editTx'
import Settings from './Settings'
import SavingsGoalEditor from './SavingsGoalEditor'
import GoalBreakdown from './GoalBreakdown'
import RecurringCard from './RecurringCard'
import DividendCard from './DividendCard'
import { computeSafeToSpend } from './safeToSpend'
import { useToast } from './toast'
import { idr, idrRaw, money, toggleMasked, useMasked } from './privacy'
import DebtHealth, { CcUtilization } from './DebtHealth'
import SetupChecklist from './SetupChecklist'
import RecentHistory from './RecentHistory'
import ReimbursementPanel, { ReimbursementStrip, toSourceAccounts } from './Reimbursement'

// Display amounts go through privacy.ts: masked globally when the
// eye toggle is on; idrRaw only for toasts/confirm dialogs.
const fmtDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}
const periodLabel = (per: { start_date: string; end_date: string; is_current?: boolean }) =>
  `${fmtDate(per.start_date)} → ${fmtDate(per.end_date)} (${per.is_current ? 'active' : 'planned'})`
function loadUiState<T>(key: string, fallback: T): T {
  try {
    const raw = sessionStorage.getItem(`pl-ui-${key}`)
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback
  } catch { return fallback }
}
function saveUiState(key: string, value: unknown) {
  try { sessionStorage.setItem(`pl-ui-${key}`, JSON.stringify(value)) } catch { /* private mode */ }
}
const errText = (e: unknown, fallback: string) =>
  e instanceof Error && e.message ? e.message : fallback

type Tab = 'home' | 'transactions' | 'budget' | 'settings'
const TABS: { id: Tab; icon: string; label: string }[] = [
  { id: 'home', icon: '🏠', label: 'Home' },
  { id: 'budget', icon: '📊', label: 'Budget' },
  { id: 'transactions', icon: '🧾', label: 'Transactions' },
  { id: 'settings', icon: '⚙️', label: 'Settings' },
]

function Collapsible({ title, open, onToggle, badge, summary, children }: {
  title: string; open: boolean; onToggle: () => void; badge?: string
  summary?: ReactNode; children: ReactNode
}) {
  return (
    <div className="tma-card">
      <button className="tma-collapse-head" onClick={onToggle} aria-expanded={open}>
        <span className="tma-card-title">{title}</span>
        {badge && <span className="tma-collapse-badge">{badge}</span>}
        <span className="tma-collapse-action">{open ? 'Close ▾' : 'Open ▸'}</span>
      </button>
      {!open && summary && <p className="tma-muted tma-hint">{summary}</p>}
      {open && <div className="tma-collapse-body">{children}</div>}
    </div>
  )
}


function mom(cur: number, prev: number | undefined): string {
  if (prev === undefined) return ''
  if (prev === 0) return cur === 0 ? ' · MoM 0%' : ' · MoM new'
  const pct = ((cur - prev) / Math.abs(prev)) * 100
  return ` · MoM ${pct >= 0 ? '+' : ''}${pct.toFixed(0)}%`
}

type MonthlyView = 'cashflow' | 'position'

function MonthlyChart({ monthly, view }: {
  monthly: MiniAppSummary['monthly']; view: MonthlyView
}) {
  const [selected, setSelected] = useState<number | null>(null)
  const values = view === 'cashflow'
    ? monthly.flatMap((m) => [m.income, m.expense, Math.abs(m.surplus)])
    : monthly.flatMap((m) => [m.tracked_assets ?? 0, m.tracked_liabilities ?? 0,
        Math.abs(m.tracked_net_worth ?? 0)])
  const max = Math.max(1, ...values)
  const W = 320, H = 120, base = 96, group = W / Math.max(1, monthly.length)
  const bw = Math.min(16, group / 3)
  const sel = selected !== null ? monthly[selected] : null
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="tma-chart" role="img"
        aria-label={view === 'cashflow'
          ? 'Income versus expense, last 6 months'
          : 'Assets versus liabilities with net worth marker, last 6 months'}>
        <line x1="0" y1={base} x2={W} y2={base} stroke="currentColor" opacity=".25" />
        {monthly.map((m, i) => {
          const x = i * group + group / 2
          const a = view === 'cashflow' ? m.income : (m.tracked_assets ?? 0)
          const b = view === 'cashflow' ? m.expense : (m.tracked_liabilities ?? 0)
          const dot = view === 'cashflow' ? m.surplus : (m.tracked_net_worth ?? 0)
          const ah = (a / max) * 78, bh = (b / max) * 78
          const aLabel = view === 'cashflow' ? 'income' : 'assets'
          const bLabel = view === 'cashflow' ? 'expense' : 'liabilities'
          const dotLabel = view === 'cashflow' ? 'surplus' : 'net worth'
          return (
            <g key={m.label} onClick={() => setSelected(i)} style={{ cursor: 'pointer' }}>
              <rect x={x - group / 2} y={0} width={group} height={H} fill="transparent">
                <title>{m.label} {aLabel} {idr(a)}, {bLabel} {idr(b)}, {dotLabel} {idr(dot)}</title>
              </rect>
              <rect x={x - bw - 1} y={base - ah} width={bw} height={ah} rx="2" fill="#2e9e6b">
                <title>{m.label} {aLabel} {idr(a)}</title></rect>
              <rect x={x + 1} y={base - bh} width={bw} height={bh} rx="2"
                fill={view === 'cashflow' ? '#d9534f' : '#d98a1f'}>
                <title>{m.label} {bLabel} {idr(b)}</title></rect>
              <circle cx={x} cy={base - Math.max(-14, Math.min(84, (dot / max) * 78))}
                r="3" fill={dot < 0 ? '#d9534f' : '#f5c542'}
                stroke="rgba(0,0,0,.35)" strokeWidth=".6">
                <title>{m.label} {dotLabel} {idr(dot)}</title></circle>
              <text x={x} y={H - 4} textAnchor="middle" fontSize="9" fill="currentColor" opacity=".65">
                {m.label.slice(0, 3)}{m.is_partial ? '*' : ''}</text>
            </g>
          )
        })}
      </svg>
      <p className="tma-muted tma-hint">
        {view === 'cashflow'
          ? '🟢 Income · 🔴 Expense · 🟡 Surplus dot'
          : '🟢 Assets · 🟠 Liabilities · 🟡 Net worth dot (🔴 when negative)'}
        {monthly.some((m) => m.is_partial) ? ' · * month to date' : ''}
      </p>
      {sel && (
        <p className="tma-hint" aria-live="polite">
          <strong>{sel.label}{sel.is_partial ? ' (month to date)' : ''}:</strong>{' '}
          {view === 'cashflow'
            ? <>income {idr(sel.income)} · expense {idr(sel.expense)} · surplus {idr(sel.surplus)}</>
            : <>assets {idr(sel.tracked_assets ?? 0)} · liabilities {idr(sel.tracked_liabilities ?? 0)}
                {' '}· net worth {idr(sel.tracked_net_worth ?? 0)}
                {sel.debt_to_asset_ratio != null
                  ? ` · debt-to-asset ${(sel.debt_to_asset_ratio * 100).toFixed(0)}%` : ''}</>}
        </p>
      )}
    </div>
  )
}

function MonthlyCard({ monthly }: { monthly: MiniAppSummary['monthly'] }) {
  const [view, setView] = useState<MonthlyView>(() => {
    try {
      const raw = sessionStorage.getItem('pl-ui-monthly-view')
      return raw === 'cashflow' ? 'cashflow' : 'position'
    } catch { return 'position' }
  })
  const pick = (v: MonthlyView) => {
    setView(v)
    try { sessionStorage.setItem('pl-ui-monthly-view', v) } catch { /* private mode */ }
  }
  const empty = monthly.every((m) => !m.income && !m.expense
    && !(m.tracked_assets ?? 0) && !(m.tracked_liabilities ?? 0))
  const first = monthly[0]
  const last = monthly[monthly.length - 1]
  const nwChange = first && last
    ? (last.tracked_net_worth ?? 0) - (first.tracked_net_worth ?? 0) : 0
  return (
    <div>
      <div className="tma-seg" role="tablist" aria-label="Monthly view">
        <button role="tab" aria-selected={view === 'position'}
          className={view === 'position' ? 'on' : ''}
          onClick={() => pick('position')}>Assets vs Liabilities</button>
        <button role="tab" aria-selected={view === 'cashflow'}
          className={view === 'cashflow' ? 'on' : ''}
          onClick={() => pick('cashflow')}>Cash flow</button>
      </div>
      {empty ? (
        <p className="tma-muted tma-hint">📭 No data yet.</p>
      ) : (<>
        <MonthlyChart monthly={monthly} view={view} />
        {last && (
          <p className="tma-hint">
            Net worth {nwChange >= 0 ? 'up' : 'down'} <strong className={nwChange < 0 ? 'tma-neg' : 'tma-pos'}>
              {idr(Math.abs(nwChange))}</strong> over 6 months
            {last.debt_to_asset_ratio != null
              ? <> · debt-to-asset <strong>{(last.debt_to_asset_ratio * 100).toFixed(0)}%</strong></>
              : null}
          </p>
        )}
      </>)}
      {monthly.map((m, i) => {
        const prev = monthly[i - 1]
        return (
          <div className="tma-grid-block" key={m.label}>
            <div className="tma-grid-row">
              <span className="tma-name">{m.label}{m.is_partial ? ' *' : ''}
                <small className="tma-muted"> · 🟢 {idr(m.income)}{mom(m.income, prev?.income)}
                  {' '}· 🔴 {idr(m.expense)}{mom(m.expense, prev?.expense)}</small></span>
              <strong className={`tma-amt ${m.surplus < 0 ? 'tma-neg' : 'tma-pos'}`}>
                {idr(m.surplus)}<small className="tma-muted">{mom(m.surplus, prev?.surplus)}</small></strong>
            </div>
            <p className="tma-muted tma-hint tma-monthly-position">
              Assets {idr(m.tracked_assets ?? 0)} · Liabilities {idr(m.tracked_liabilities ?? 0)}
              {' '}· Net worth <strong className={(m.tracked_net_worth ?? 0) < 0 ? 'tma-neg' : 'tma-pos'}>
                {idr(m.tracked_net_worth ?? 0)}</strong>
              {m.net_worth_change != null && <> · Δ {idr(m.net_worth_change)}</>}
              {m.debt_to_asset_ratio != null
                && <> · debt-to-asset {(m.debt_to_asset_ratio * 100).toFixed(0)}%</>}
            </p>
          </div>
        )
      })}
    </div>
  )
}

export default function App() {
  const toast = useToast()
  const [data, setData] = useState<MiniAppSummary | null>(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>('home')
  const [edit, setEdit] = useState<{ id: number; initial: EditInitial } | null>(null)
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
      accounts: true, liabilities: true, monthly: false, goals: false, allocation: true, recent: true, cycle: false, budgetCategories: false,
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
  // Two-page feel (Alex, 22 Dec 2026): tapping the Pocket Ledger
  // title swaps to the Dividend page and back. Only reachable
  // when the summary carries dividend data (DEVTEST today;
  // Production summary dividend=null, title stays plain text).
  const [page, setPage] = useState<'ledger' | 'dividend'>('ledger')
  const [editingGoal, setEditingGoal] = useState<MiniAppSummary['goals'][number] | null>(null)
  const [planDraftNotice, setPlanDraftNotice] = useState('')
  const [overallDraftNotice, setOverallDraftNotice] = useState('')
  const draftToastShown = useRef<Set<string>>(new Set())

  useEffect(() => { applyTheme(theme) }, [theme])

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

  function planningBudgets(d: MiniAppSummary | null): BudgetHealth[] {
    if (!d) return []
    if (d.budgets && d.budgets.length > 0) return d.budgets
    return d.budget ? [d.budget] : []
  }
  function selectedBudget(d: MiniAppSummary | null,
                          preferPeriodId?: number | null): BudgetHealth | null {
    const list = planningBudgets(d)
    return list.find((b) => b.period.id === (preferPeriodId ?? selectedPeriodId))
      ?? list.find((b) => b.period.is_current) ?? list[0] ?? null
  }
  const envOf = (d: MiniAppSummary | null) => d?.environment ?? 'test'

  function applyOverall(b: BudgetHealth, env: string) {
    const draft = getOverallDraft(env, periodDraftKey(b.period))
    if (draft && draft.value !== String(b.period.overall_limit || '')) {
      setOverall(draft.value)
      setOverallDraftNotice(
        '📝 Draft restored — tap Save Budget Config.')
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
            `📝 Draft ${openParent.name} restored — tap Save.`)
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
    if (!confirm(action === 'next'
      ? `Create the next payday cycle ${label}? Category ceilings will be copied from the latest period.`
      : `Create the active budget period ${label}? Existing periods and their overall limits stay unchanged.`)) return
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
      ? `📝 Draft ${b.name} restored — tap Save.`
      : '')
  }

  async function removeCategory(id: number, name: string) {
    if (busy) return
    if (!confirm(`Delete category "${name}"?\n\nIf never used: permanently deleted. If it has transactions/budget/subcategories: deactivated (hidden), history stays safe.`)) return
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
  const removeTx = async (id: number, label: string, amount: number,
                          refresh = true): Promise<boolean> => {
    if (!confirm(`Delete transaction "${label}" (${idrRaw(Math.abs(amount))})?\n\nBalances and allocation actuals will revert.`)) return false
    try {
      await deleteTransaction(initData, id)
      toast.success(`Transaction ${label} ${idrRaw(Math.abs(amount))} deleted. Balances reverted.`)
      setEdit(null)
      if (refresh) load(initData)
      return true
    } catch (e) {
      toast.error(`Failed to delete transaction ${label}: ${errText(e, 'unknown error')}. Nothing was deleted.`)
      return false
    }
  }

  async function removeGoal(id: number, name: string) {
    if (busy) return
    if (!confirm(`Delete savings goal "${name}"?\n\nIf it is empty (no allocations and no linked-account history): permanently deleted. If it has history: deactivated (hidden). Account balance, reserved status and transactions stay unchanged.`)) return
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
    <div className="tma-card">
      <div className="tma-collapse-head" aria-label="Savings Goals">
        <span className="tma-card-title">🎯 Savings Goals</span>
      </div>
      <div className="tma-collapse-body">
      {data.goals.map((g) => {
        const current = g.current_saved ?? g.current_amount ?? 0
        const pct = g.target_amount
          ? Math.min(100, (current / g.target_amount) * 100) : 0
        return (
          <div key={g.id} className="tma-grid-block">
            <div className="tma-grid-row tma-goal-row tma-goal-row-home">
              <span className="tma-name">{g.name}</span>
              <strong className="tma-amt">{idr(current)}
                {g.target_amount ? <span className="tma-muted"> / {idr(g.target_amount)}</span> : ''}</strong>
              <button type="button" className="tma-del"
                aria-label={`Edit savings goal ${g.name}`}
                onClick={() => setEditingGoal(g)}>✏️</button>
              <button type="button" className="tma-del"
                aria-label={`Delete savings goal ${g.name}`}
                onClick={() => removeGoal(g.id, g.name)}>🗑️</button>
            </div>
            <GoalBreakdown goal={g} />
            {g.target_amount ? (
              <div className="tma-bar tma-bar-goal"><div style={{ transform: `scaleX(${(pct)/100})` }} /></div>
            ) : null}
          </div>
        )
      })}
      </div>
    </div>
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
    <Collapsible title="🟣 Allocation" open={openCards.allocation ?? true}
      onToggle={() => toggleCard('allocation')}>
      {allocationRows.map((r) => {
        const pct = r.planned > 0
          ? Math.min(100, Math.max(0, (r.actual / r.planned) * 100)) : 0
        return (
          <div key={r.id} className="tma-grid-block">
            <div className="tma-grid-row">
              <span className="tma-name">🟣 {r.name}</span>
              <strong className="tma-amt">{idr(r.actual)}
                {r.planned > 0
                  ? <span className="tma-muted"> / {idr(r.planned)}</span>
                  : <span className="tma-muted"> · no budget</span>}</strong>
            </div>
            {r.planned > 0 && (
              <div className="tma-bar tma-bar-goal"><div style={{ transform: `scaleX(${(pct)/100})` }} /></div>
            )}
          </div>
        )
      })}
      <p className="tma-muted tma-hint">Tagged transfers/repayments fill this. Not spending.</p>
    </Collapsible>
  )

  return (
    <main className="tma-shell">
      <header className="tma-header">
        {data?.dividend ? (
          <button type="button" className="tma-title-btn"
            aria-pressed={page === 'dividend'}
            aria-label={page === 'dividend'
              ? 'Kembali ke halaman Pocket Ledger'
              : 'Buka halaman Perjalanan'}
            title={page === 'dividend'
              ? 'Tap untuk kembali ke Pocket Ledger'
              : 'Tap untuk buka Perjalanan'}
            onClick={() => {
              setReimbOpen(false)
              setPage((v) => v === 'dividend' ? 'ledger' : 'dividend')
            }}>
            <span>{page === 'dividend'
              ? '🌱 Perjalanan' : '💰 Pocket Ledger'}</span>
            <span className="tma-title-swap" aria-hidden="true">
              {page === 'dividend' ? '⇄ 💰' : '⇄ 🌱'}</span>
          </button>
        ) : <p>💰 Pocket Ledger</p>}
        <div className="tma-header-actions">
          {data?.environment === 'production'
            ? <span className="tma-environment tma-env-prod">🚀 PRODUCTION</span>
            : <span className="tma-environment">🧪 TEST</span>}
          <button type="button" className="tma-theme-toggle tma-mask-toggle"
            onClick={toggleMasked}
            aria-label={masked ? 'Show balances' : 'Hide balances'}
            aria-pressed={masked}
            title={masked ? 'Show balances' : 'Hide balances'}>
            <span aria-hidden="true">{masked ? '🙈' : '🐵'}</span>
          </button>
          <button type="button" className="tma-theme-toggle"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            aria-pressed={theme === 'dark'}
            title={theme === 'dark' ? 'Light mode' : 'Dark mode'}>
            <span aria-hidden="true">{theme === 'dark' ? '☀️' : '🌙'}</span>
          </button>
        </div>
      </header>
      {data?.dividend && (
        <nav className="tma-page-switch" aria-label="Halaman">
          <button type="button" aria-pressed={page === 'ledger'}
            className={page === 'ledger' ? 'is-active' : ''}
            onClick={() => setPage('ledger')}>💰 Ledger</button>
          <button type="button" aria-pressed={page === 'dividend'}
            className={page === 'dividend' ? 'is-active' : ''}
            onClick={() => { setReimbOpen(false); setPage('dividend') }}>
            🌱 Perjalanan</button>
        </nav>
      )}
      <section className="tma-content" aria-live="polite">
        {error && (<div className="tma-state tma-error" role="alert">
          <p>{error}</p>
          {initData && <button type="button" className="tma-secondary"
            onClick={() => { setError(''); load(initData) }}>↻ Retry</button>}
        </div>)}
        {!error && !data && <div className="tma-state" role="status" aria-busy="true">Loading…</div>}
        {data && (
          <div className="tma-tabpane" key={`${page}-${tab}`}>
            {page === 'dividend' && data.dividend && (<>
              <button type="button" className="tma-secondary tma-page-back"
                onClick={() => setPage('ledger')}>
                ⬅️ Pocket Ledger</button>
              <DividendCard initData={initData}
                dividend={data.dividend}
                isTest={data.environment !== 'production'}
                onChanged={() => load(initData)} />
            </>)}
            {page === 'ledger' && tab === 'home' && reimbOpen && (
              <ReimbursementPanel initData={initData}
                sources={toSourceAccounts(
                  data.position.asset_accounts, liabilities)}
                liquidTotal={data.position.available_balance}
                onBack={() => setReimbOpen(false)}
                onChanged={() => load(initData)} />
            )}
            {page === 'ledger' && tab === 'home' && !reimbOpen && (<>
              <div className={`tma-hero${data.position.tracked_net_worth < 0 ? ' tma-hero-danger' : data.position.tracked_liabilities > 0 ? ' tma-hero-debt' : ''}`}>
                <p className="tma-hero-hi">Hi {data.user.first_name} 👋 · Available</p>
                <h1 className="tma-balance">{idr(data.position.available_balance)}</h1>
                <p className="tma-hero-line">
                  🧭 Net worth <strong>{idr(data.position.tracked_net_worth)}</strong>
                  {data.position.tracked_net_worth < 0 && data.position.tracked_liabilities > 0
                    ? <span className="tma-hero-warn"> · ⚠️ debt &gt; assets</span>
                    : data.position.tracked_net_worth < 0
                      ? <span className="tma-hero-warn"> · ⚠️ negative asset account</span>
                    : data.position.tracked_liabilities > 0
                      ? <span className="tma-hero-debt-text"> · debt {idr(data.position.tracked_liabilities)}</span>
                      : ' · debt-free 🎉'}
                </p>
                {data.position.asset_accounts.some((a) => a.reserved && a.currency !== 'USD') && (
                  <p className="tma-hero-sub">🔒 {idr(data.position.asset_accounts
                    .filter((a) => a.reserved && a.currency !== 'USD')
                    .reduce((sum, a) => sum + a.balance_as_of, 0))} reserved</p>)}
                {data.position.asset_accounts.filter((a) => a.currency === 'USD' && a.active !== false).map((a) => (
                  <p className="tma-hero-sub" key={a.account_id}>🇺🇸 {a.name} <strong>{money(a.balance_as_of, 'USD')}</strong>{data.position.fx_estimate ? <> ≈ <strong>{idr(data.position.fx_estimate.estimated_usd_idr)}</strong> est.</> : ' · separate, not converted'}</p>))}
                {data.position.fx_estimate && (<>
                  <p className="tma-hero-sub">📊 Est. total assets <strong>{idr(data.position.fx_estimate.estimated_total_assets)}</strong> (IDR {idr(data.position.tracked_assets)} + US est.)</p>
                  <p className="tma-hero-sub">📊 Est. net worth <strong>{idr(data.position.fx_estimate.estimated_net_worth)}</strong></p>
                  <p className="tma-hero-sub">💱 USD/IDR {data.position.fx_estimate.rate.toLocaleString('id-ID')} · {data.position.fx_estimate.rate_date} · {data.position.fx_estimate.source}{data.position.fx_estimate.stale ? ' · ⚠️ stale' : ''}</p>
                </>)}
              </div>

              <ReimbursementStrip
                amount={data.reimbursement?.amount ?? 0}
                claimCount={data.reimbursement?.claim_count ?? 0}
                onOpen={() => setReimbOpen(true)} />

              {(() => {
                const active = planningBudgets(data)
                  .find((b) => b.period.is_current) ?? null
                const today = data.recurring?.today
                  ?? new Date().toISOString().slice(0, 10)
                const safe = computeSafeToSpend(active, today)
                return (
                  <div className="tma-card tma-safe">
                    {safe.state === 'ok' || safe.state === 'over' ? (<>
                      <button type="button" className="tma-safe-main"
                        aria-expanded={safeOpen}
                        onClick={() => setSafeOpen((v) => !v)}>
                        <span className="tma-safe-label">
                          🎯 Left today {safeOpen ? '▾' : '▸'}</span>
                        <span className={`tma-safe-amount${safe.state === 'over' ? ' tma-safe-over' : ''}`}>
                          {safe.state === 'over'
                            ? `⚠️ over budget by ${idr(-safe.remaining)}`
                            : idr(safe.daily)}
                        </span>
                      </button>
                      {safe.filled < safe.total && (
                        <p className="tma-muted tma-hint">
                          {safe.filled}/{safe.total} ceilings set</p>)}
                      {safeOpen && (
                        <p className="tma-muted tma-hint tma-safe-math">
                          {idr(safe.remaining)} left ÷ {safe.daysLeft} day
                          {safe.daysLeft === 1 ? '' : 's'} incl. today · basis{' '}
                          {idr(safe.basis)}
                          {safe.overallCapped
                            ? ' (overall limit caps ceilings)' : ''}
                          {' '}· spent {idr(safe.expenseActual)} · allocation excluded
                        </p>)}
                    </>) : (<>
                      <p className="tma-safe-label">🎯 Left today</p>
                      <p className="tma-muted tma-hint">
                        {safe.state === 'no-ceilings'
                          ? 'Set ceilings to see daily safe-to-spend.'
                          : 'No active period — set one up first.'}
                      </p>
                      <button type="button" className="tma-secondary tma-safe-cta"
                        onClick={() => setTab('budget')}>
                        📊 Open Budget</button>
                    </>)}
                  </div>
                )
              })()}

              <SetupChecklist data={data}
                onOpenBudget={(periodId, categoryId) => {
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
                }} />

              {data.recurring && (
                <RecurringCard recurring={data.recurring}
                  openAddSignal={recurringAddSignal}
                  prefillName={recurringPrefill}
                  initData={initData} onDone={() => load(initData)}
                  liabilities={liabilities}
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

              <Collapsible title="🏦 Accounts" open={openCards.accounts}
                onToggle={() => toggleCard('accounts')}
                badge={`${data.position.asset_accounts.filter((a) => a.active !== false).length} accounts`}>
                {data.position.asset_accounts.filter((a) => a.active !== false).map((a) => (
                  <div className="tma-grid-row" key={a.account_id}>
                    <span className="tma-name">🏦 {a.name}
                      <small className="tma-muted"> · {(a.subtype ?? 'ASSET').replaceAll('_', ' ')}{a.reserved ? ' · 🔒 reserved' : ''}</small>
                      {a.description && <small className="tma-muted tma-account-description">{a.description}</small>}</span>
                    <strong className={`tma-amt ${a.balance_as_of < 0 ? 'tma-neg' : ''}`}>{money(a.balance_as_of, a.currency)}</strong>
                  </div>
                ))}
              </Collapsible>

              <Collapsible title="💳 Liabilities" open={openCards.liabilities}
                onToggle={() => toggleCard('liabilities')}
                badge={data.position.tracked_liabilities > 0 ? idr(data.position.tracked_liabilities) : 'clear 🎉'}>
                {(data.reimbursement?.amount ?? 0) > 0 && (
                  <button type="button"
                    className="tma-grid-row tma-row-btn"
                    onClick={() => setReimbOpen(true)}
                    aria-label="Buka daftar klaim reimburse istri">
                    <span className="tma-name">🧾 Reimburse istri
                      <small className="tma-muted"> · {data.reimbursement?.claim_count ?? 0} klaim · tap untuk bayar</small></span>
                    <strong className="tma-amt tma-neg">
                      debt {idr(data.reimbursement?.amount ?? 0)}</strong>
                  </button>
                )}
                {liabilities.length === 0
                  && (data.reimbursement?.amount ?? 0) === 0
                  ? <p className="tma-muted tma-hint">No liabilities 🎉</p>
                  : liabilities.map((l) => (
                    <div key={l.account_id}>
                      <div className="tma-grid-row tma-liability-row">
                        <span className="tma-name">💳 {l.name}
                          {l.subtype ? <small className="tma-muted tma-debt-detail">{({ CREDIT_CARD: 'Kartu kredit', LOAN: 'Pinjaman', PERSONAL_DEBT: 'Utang pribadi', PAYLATER: 'Paylater' } as Record<string, string>)[l.subtype] ?? l.subtype.replaceAll('_', ' ')}</small> : null}</span>
                        <strong className={`tma-amt ${l.balance_as_of > 0 ? 'tma-neg' : 'tma-pos'}`}>
                          {l.balance_as_of > 0 ? `utang ${idr(l.balance_as_of)}` : 'lunas ✅'}</strong>
                      </div>
                      <CcUtilization owed={l.balance_as_of} limit={l.credit_limit} />
                    </div>
                  ))}
                <DebtHealth data={data.debt_health} />
              </Collapsible>

              <Collapsible title="📅 Monthly" open={openCards.monthly}
                onToggle={() => toggleCard('monthly')}>
                <MonthlyCard monthly={data.monthly} />
              </Collapsible>

              {allocationCard}
              {goalsCard}
            </>)}

            {page === 'ledger' && tab === 'transactions' && (
              <div className="tma-card">
                <h2 className="tma-card-title">{edit ? `✏️ Edit Transaction #${edit.id}` : '➕ Add Transaction'}</h2>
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
                  <button className="tma-secondary" onClick={() => { setEdit(null); setTab('home') }}>
                    ✖️ Cancel edit
                  </button>
                  <button className="tma-secondary tma-danger"
                    onClick={() => removeTx(edit.id,
                      edit.initial.description || `Transaction #${edit.id}`,
                      edit.initial.amount)}>
                    🗑️ Delete transaction
                  </button>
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
              </div>
            )}

            {page === 'ledger' && tab === 'budget' && (<>
              {selectedBudget(data) ? (() => {
                const sel = selectedBudget(data)!
                const planning = data.budget_planning
                const totalCeiling = sel.parents.reduce((a, b) => a + (b.ceiling || 0), 0)
                const actualTotal = sel.parents.reduce((a, b) => a + (b.actual || 0), 0)
                const expenseActual = sel.parents.reduce(
                  (a, b) => a + (b.expense_actual ?? (b.tx_type === 'ALLOCATION' ? 0 : b.actual || 0)), 0)
                const allocationActual = sel.parents.reduce(
                  (a, b) => a + (b.allocation_actual ?? 0), 0)
                const filled = sel.parents.filter((b) => b.ceiling > 0).length
                const overallLimit = sel.period.overall_limit || 0
                const basis = overallLimit > 0 ? overallLimit : totalCeiling
                const remaining = basis - actualTotal
                const usedPct = basis > 0 ? Math.min(100, (actualTotal / basis) * 100) : 0
                const unallocated = overallLimit - totalCeiling
                const categoriesKey = periodDraftKey(sel.period)
                const categoriesOpen = categoriesManualOpen[categoriesKey]
                  ?? (filled === 0 || !!openCards.budgetCategories)
                return (
                <div className="tma-card">
                  <h2 className="tma-card-title">📊 Budget {sel.period.start_date} → {sel.period.end_date}
                    {sel.period.is_current
                      ? <small className="tma-pos"> · active</small>
                      : <small className="tma-muted"> · planned</small>}</h2>
                  {planningBudgets(data).length > 1 && (
                    <div className="tma-form">
                      <label>Budget period
                        <select value={sel.period.id ?? ''}
                          onChange={(e) => {
                            const b = planningBudgets(data).find(
                              (x) => x.period.id === Number(e.target.value))
                            if (b) pickPeriod(b)
                          }}>
                          {planningBudgets(data).map((b) => (
                            <option key={b.period.id} value={b.period.id}>
                              {b.period.is_current ? '🟢 Active · ' : '⏭️ '}
                              {b.period.start_date} → {b.period.end_date}
                            </option>
                          ))}
                        </select></label>
                    </div>
                  )}
                  {!sel.period.is_current && (
                    <p className="tma-muted tma-hint">⏭️ Not started.</p>
                  )}
                  <div className="tma-budget-summary" aria-label="Budget versus actual summary">
                    <div className="tma-row"><span>Overall limit</span>
                      <strong className="tma-amt">{overallLimit > 0 ? idr(overallLimit) : 'not set'}</strong></div>
                    <div className="tma-row"><span>Category ceilings ({filled}/{sel.parents.length})</span>
                      <strong className="tma-amt">{idr(totalCeiling)}</strong></div>
                    <div className="tma-row"><span>🔴 Spent</span>
                      <strong className="tma-amt">{idr(expenseActual)}</strong></div>
                    <div className="tma-row"><span>🟣 Allocated</span>
                      <strong className="tma-amt">{idr(allocationActual)}</strong></div>
                    <div className="tma-row"><span>Remaining</span>
                      <strong className={`tma-amt ${remaining < 0 ? 'tma-neg' : 'tma-pos'}`}>{idr(remaining)}</strong></div>
                    {basis > 0 && (
                      <div className="tma-bar" role="progressbar" aria-valuenow={Math.round(usedPct)}
                        aria-valuemin={0} aria-valuemax={100}
                        aria-label={`Actual spending is ${usedPct.toFixed(0)} percent of the budget`}>
                        <div className={actualTotal > basis ? 'over' : ''} style={{ transform: `scaleX(${(usedPct)/100})` }} />
                      </div>
                    )}
                    <p className="tma-muted tma-hint">
                      {basis > 0
                        ? `${usedPct.toFixed(0)}% used · `
                        : 'No limit set · '}
                      {overallLimit > 0
                        ? (unallocated >= 0
                          ? <>unallocated <strong className="tma-pos">{idr(unallocated)}</strong></>
                          : <>⚠️ over-allocated <strong className="tma-neg">{idr(-unallocated)}</strong></>)
                        : 'overall limit not set'}
                    </p>
                  </div>
                  {planning && !planning.has_active && planning.active_start_date && (
                    <button className="tma-submit" disabled={busy === 'period'}
                      onClick={() => createPeriod('current')}>
                      {busy === 'period' ? 'Saving…' : `➕ Create active period ${fmtDate(planning.active_start_date)} → ${fmtDate(planning.active_end_date ?? '')}`}
                    </button>
                  )}
                  {planning?.can_create_next && planning.next_start_date ? (
                    <button className="tma-secondary" disabled={busy === 'period'}
                      onClick={() => createPeriod('next')}>
                      {busy === 'period' ? 'Saving…' : `⏭️ Create next payday cycle ${fmtDate(planning.next_start_date)} → ${fmtDate(planning.next_end_date ?? '')} (copy ceilings) · planning ${planning.future_count}/${planning.max_future}`}
                    </button>
                  ) : planning && planning.future_count >= planning.max_future ? (
                    <p className="tma-muted tma-hint">Planning {planning.future_count}/{planning.max_future} — max.</p>
                  ) : null}
                  {!categoriesOpen && <button type="button" className="tma-submit tma-ceiling-cta"
                    aria-expanded={categoriesOpen} aria-controls="budget-categories-list"
                    onClick={() => {
                      setCategoriesOpen(categoriesKey, true)
                      document.getElementById('budget-categories-head')
                        ?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
                    }}>
                    ✏️ {filled === 0 ? 'Set' : 'Edit'} category ceilings ({filled}/{sel.parents.length} filled)
                  </button>}
                  <button type="button" id="budget-categories-head"
                    className="tma-collapse-head tma-budget-categories-head"
                    aria-expanded={categoriesOpen} aria-controls="budget-categories-list"
                    onClick={() => setCategoriesOpen(categoriesKey, !categoriesOpen)}>
                    <span className="tma-card-title">🏷️ Categories · {filled}/{sel.parents.length} ceilings · actual {idr(actualTotal)} / ceiling {idr(totalCeiling)}</span>
                    <span className="tma-collapse-action">{categoriesOpen ? 'Close ▾' : 'Open ▸'}</span>
                  </button>
                  {categoriesOpen && (<div id="budget-categories-list">
                                    {sel.parents.map((b) => {
                    const over = b.ceiling > 0 && b.actual > b.ceiling
                    const pct = b.ceiling > 0 ? Math.min(100, (b.actual / b.ceiling) * 100) : 0
                    const left = b.ceiling - b.actual
                    const editAllocTotal = expandedParent === b.id
                      ? (b.children ?? []).reduce((a, c) =>
                          a + (Number(String(allocEdit[c.id] ?? '').replace(/\D/g, '')) || 0), 0)
                      : 0
                    return (
                      <div key={b.id} className="tma-grid-block">
                        <div className="tma-budget-row">
                          <button className="tma-name tma-name-btn" aria-expanded={expandedParent === b.id}
                            onClick={() => toggleParent(b)}>
                            {expandedParent === b.id ? '▾ ' : '▸ '}{b.tx_type === 'ALLOCATION' ? '🟣 ' : ''}{b.name}
                            {(b.children?.length ?? 0) > 0 &&
                              <small className="tma-muted"> · {b.children!.length} sub</small>}
                          </button>
                          <strong className={`tma-amt ${over ? 'tma-neg' : ''}`}>
                            {b.ceiling > 0
                              ? (over ? `⚠️ ${idr(left)}` : `${idr(left)} left`)
                              : <span className="tma-muted">no ceiling</span>}
                          </strong>
                          <button className="tma-del" aria-label={`Delete category ${b.name}`}
                            onClick={() => removeCategory(b.id, b.name)}>🗑️</button>
                        </div>
                        {b.ceiling > 0 ? (<>
                          <div className="tma-bar tma-bar-mini">
                            <div className={over ? 'over' : ''} style={{ transform: `scaleX(${(pct)/100})` }} />
                          </div>
                          <p className="tma-muted tma-hint tma-budget-left">
                            {over
                              ? <>⚠️ over by <strong className="tma-neg">{idr(-left)}</strong> · </>
                              : null}
                            {b.tx_type === 'ALLOCATION' ? 'allocated' : 'spent'}{' '}
                            {idr(b.actual)} of {idr(b.ceiling)} · {pct.toFixed(0)}% used
                          </p>
                        </>) : b.actual > 0 ? (
                          <p className="tma-muted tma-hint tma-budget-left">
                            ⚠️ {b.tx_type === 'ALLOCATION' ? 'allocated' : 'spent'} {idr(b.actual)} with no ceiling set{' '}
                            <button type="button" className="tma-pill"
                              aria-label={`Set ceiling for ${b.name}`}
                              onClick={() => {
                                if (expandedParent !== b.id) toggleParent(b)
                              }}>Set ceiling</button>
                          </p>
                        ) : null}
                        {expandedParent === b.id && (b.children?.length ?? 0) > 0 && (
                          <p className="tma-muted tma-hint">
                            🧮 Allocated to subcategories {idr(b.allocated ?? 0)}
                            {b.ceiling > 0 && <> · unallocated{' '}
                              <strong className={(b.unallocated ?? 0) < 0 ? 'tma-neg' : 'tma-pos'}>
                                {idr(b.unallocated ?? 0)}</strong></>}
                          </p>)}
                        {expandedParent === b.id && ceilingEdit?.id === b.id && (
                          <div className="tma-ceiling-edit">
                            {planDraftNotice && (
                              <p className="tma-hint tma-draft-notice" aria-live="polite">📝 {planDraftNotice}</p>
                            )}
                            <label>Ceiling {b.name} (Rp{editAllocTotal > 0 ? ', auto = subcategory total, locked' : ', manual'})
                              <input inputMode="numeric" disabled={editAllocTotal > 0}
                                value={editAllocTotal > 0 ? String(editAllocTotal) : ceilingEdit.value}
                                onChange={(e) => {
                                  const value = e.target.value.replace(/\D/g, '')
                                  setCeilingEdit({ id: b.id, value })
                                  savePlanDraft(envOf(data), categoriesKey, b.id, value, allocEdit)
                                  setPlanDraftNotice('📝 Unsaved draft — tap Save.')
                                }}
                                placeholder={editAllocTotal > 0 ? `auto ${editAllocTotal}` : '500000'} /></label>
                            {editAllocTotal > 0 && (
                              <p className="tma-hint" aria-live="polite">🔒 Ceiling = subcategory total <strong>{idr(editAllocTotal)}</strong> — zero all for manual.</p>
                            )}
                            {(b.children?.length ?? 0) === 0 ? (
                              <p className="tma-muted tma-hint">No subcategories — add in Settings.</p>
                            ) : (<>
                              <p className="tma-muted tma-hint">Subcategories:</p>
                              {b.children!.map((c) => (
                                <label key={c.id}>
                                  <span className="tma-sub-label-row">↳ {c.tx_type === 'ALLOCATION' ? '🟣 ' : ''}{c.name}
                                    <button type="button" className="tma-del" aria-label={`Delete subcategory ${c.name}`}
                                      onClick={(e) => { e.preventDefault(); removeCategory(c.id, c.name) }}>🗑️</button>
                                    {c.allocated > 0
                                      ? <small className="tma-muted">· {idr(c.allocated - c.actual)} left · used {idr(c.actual)} of {idr(c.allocated)}</small>
                                      : c.actual > 0
                                        ? <small className="tma-muted">· used {idr(c.actual)} · no allocation</small>
                                        : null}
                                  </span>
                                  <input inputMode="numeric" value={allocEdit[c.id] ?? ''}
                                    onChange={(e) => {
                                      const next = { ...allocEdit,
                                        [c.id]: e.target.value.replace(/\D/g, '') }
                                      setAllocEdit(next)
                                      savePlanDraft(envOf(data), categoriesKey, b.id,
                                        ceilingEdit?.value ?? '', next)
                                      setPlanDraftNotice('📝 Unsaved draft — tap Save.')
                                    }}
                                    placeholder="0" /></label>
                              ))}
                            </>)}
                            <button className="tma-submit" disabled={busy === 'plan'}
                              onClick={() => savePlan(b)}>
                              {busy === 'plan' ? 'Saving…' : '💾 Save Ceiling + Allocations'}</button>
                          </div>
                        )}
                      </div>
                    )
                  })}
                  </div>)}
                </div>
                )
              })() : (
                <div className="tma-card">
                  <p className="tma-muted tma-hint">No period yet.</p>
                  <button className="tma-submit" disabled={busy === 'period'}
                    onClick={() => createPeriod('current')}>
                    {busy === 'period' ? 'Saving…' : '➕ Create first budget period'}
                  </button>
                </div>
              )}
              <Collapsible title="🔁 Budget Cycle" open={!!openCards.cycle}
                onToggle={() => toggleCard('cycle')}
                summary={<>🟢 Active {data.budget
                  ? `${data.budget.period.start_date} → ${data.budget.period.end_date}`
                  : 'none yet'}{selectedBudget(data) && !selectedBudget(data)!.period.is_current
                  && <> · ⏭️ Planning {selectedBudget(data)!.period.start_date} → {selectedBudget(data)!.period.end_date}</>}
                  </>}>
                <div className="tma-row"><span>Active</span>
                  <strong className="tma-amt">{data.budget ? `${data.budget.period.start_date} → ${data.budget.period.end_date}` : 'none yet'}</strong></div>
                <div className="tma-row"><span>Cycle</span>
                  <strong className="tma-amt">{data.budget_config
                    ? (data.budget_config.cycle_type === 'PAYDAY'
                      ? `Payday on day ${data.budget_config.payday_anchor}` : 'Calendar month')
                    : 'not set'}</strong></div>
                {planningBudgets(data).length > 1 && (
                  <div className="tma-form">
                    <label>Planning period
                      <select value={selectedBudget(data)?.period.id ?? ''}
                        onChange={(e) => {
                          const b = planningBudgets(data).find(
                            (x) => x.period.id === Number(e.target.value))
                          if (b) pickPeriod(b)
                        }}>
                        {planningBudgets(data).map((b) => (
                          <option key={b.period.id} value={b.period.id}>
                            {b.period.is_current ? '🟢 Active · ' : '⏭️ '}
                            {b.period.start_date} → {b.period.end_date}
                          </option>
                        ))}
                      </select></label>
                  </div>
                )}
                <div className="tma-form">
                  <label>Cycle type
                    <select value={cycleType} onChange={(e) => setCycleType(e.target.value)}>
                      <option value="CALENDAR_MONTH">📅 Calendar month</option>
                      <option value="PAYDAY">💸 Payday</option>
                    </select></label>
                  {cycleType === 'PAYDAY' && (
                    <label>Payday date (1-28)
                      <input inputMode="numeric" value={anchor}
                        onChange={(e) => setAnchor(e.target.value.replace(/\D/g, '').slice(0, 2))} /></label>)}
                  {selectedBudget(data) && (() => {
                    const sel = selectedBudget(data)!
                    const allocated = sel.parents.reduce((a, b) => a + (b.ceiling || 0), 0)
                    const limit = sel.period.overall_limit || 0
                    const unalloc = limit - allocated
                    return <p className="tma-muted tma-hint">
                      🧮 Total category ceilings: <strong>{idr(allocated)}</strong>
                      {limit > 0
                        ? unalloc >= 0
                          ? <> · unallocated <strong className="tma-pos">{idr(unalloc)}</strong></>
                          : <> · ⚠️ <strong className="tma-neg">over-allocated {idr(-unalloc)}</strong></>
                        : ' · overall limit not set'}
                    </p>
                  })()}
                  {selectedBudget(data) && selectedBudget(data)!.period.overall_limit > 0 && (() => {
                    const sel = selectedBudget(data)!
                    const allocated = sel.parents.reduce((a, b) => a + (b.ceiling || 0), 0)
                    const limit = sel.period.overall_limit
                    const pct = Math.min(100, (allocated / limit) * 100)
                    return (
                      <div>
                        <div className="tma-stack" title={`Allocated ${idr(allocated)} of ${idr(limit)}`}>
                          <div className={allocated > limit ? 'over' : ''} style={{ transform: `scaleX(${(pct)/100})` }} />
                        </div>
                        <p className="tma-muted tma-hint">Allocated {pct.toFixed(0)}% · unallocated {idr(Math.max(0, limit - allocated))}</p>
                      </div>
                    )
                  })()}
                  <label>Overall limit for {selectedBudget(data)
                      ? `${selectedBudget(data)!.period.start_date} → ${selectedBudget(data)!.period.end_date}`
                      : 'this period'} (Rp, 0 = none)
                    <input inputMode="numeric" value={overall}
                      onChange={(e) => {
                        const value = e.target.value.replace(/\D/g, '').slice(0, 12)
                        setOverall(value)
                        const selNow = selectedBudget(data)
                        if (selNow) {
                          saveOverallDraft(envOf(data), periodDraftKey(selNow.period), value)
                          setOverallDraftNotice(
                            '📝 Unsaved draft — tap Save Budget Config.')
                        }
                      }}
                      placeholder="5000000" /></label>
                  {overallDraftNotice && (
                    <p className="tma-hint tma-draft-notice" aria-live="polite">📝 {overallDraftNotice}</p>
                  )}
                  <button className="tma-submit" disabled={busy === 'config'} onClick={async () => {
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
                  }}>{busy === 'config' ? 'Saving…' : '💾 Save Budget Config'}</button>
                  {selectedBudget(data) && (
                    <button className="tma-secondary" onClick={() => {
                      const selNow = selectedBudget(data)!
                      const value = String(
                        selNow.parents.reduce((a, b) => a + (b.ceiling || 0), 0))
                      setOverall(value)
                      saveOverallDraft(envOf(data), periodDraftKey(selNow.period), value)
                      setOverallDraftNotice(
                        '📝 Unsaved draft — tap Save Budget Config.')
                    }}>
                      🧮 Auto-fill = total category ceilings
                    </button>)}
                                    {(data.budget_periods?.length ?? 0) > 0 && (<>
                    <p className="tma-muted tma-hint">📅 Periods</p>
                    {data.budget_periods!.map((bp) => (
                      <div className="tma-grid-row" key={bp.id}>
                        <span className="tma-name">{bp.start_date} → {bp.end_date}
                          {bp.is_current
                            ? <small className="tma-pos"> · active</small>
                            : <small className="tma-muted"> · {bp.tx_count} transactions</small>}
                        </span>
                        {bp.is_current
                          ? <span className="tma-muted">🔒</span>
                          : <button type="button" className="tma-del"
                              aria-label={`Delete budget period ${bp.start_date}`}
                              onClick={async () => {
                                if (busy || !confirm(`Delete budget period ${bp.start_date} → ${bp.end_date}?\n\nIts ceilings/allocations go too. Periods with transactions are rejected.`)) return
                                setBusy(`delperiod-${bp.id}`)
                                try { await deleteBudgetPeriod(initData, bp.id)
                                  toast.success(`Budget period ${fmtDate(bp.start_date)} → ${fmtDate(bp.end_date)} deleted, including its ceilings and allocations.`)
                                  load(initData)
                                } catch (e) { toast.error(`Failed to delete budget period ${fmtDate(bp.start_date)} → ${fmtDate(bp.end_date)}: ${errText(e, 'unknown error')}`) }
                                finally { setBusy('') }
                              }}>🗑️</button>}
                      </div>
                    ))}
                  </>)}
                </div>
              </Collapsible>
              {goalsCard}
            </>)}

            {page === 'ledger' && tab === 'settings' && (
              <Settings initData={initData} accounts={data.position.asset_accounts}
                liabilities={liabilities} goals={data.goals}
                onDone={() => load(initData)} />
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

      <nav className="tma-tabbar" aria-label="Main">
        {TABS.slice(0, 2).map((t) => (
          <button key={t.id} className={tab === t.id ? 'on' : ''}
            aria-current={tab === t.id ? 'page' : undefined}
            onClick={() => { setReimbOpen(false); setPage('ledger'); setTab(t.id) }}>
            <span className="tma-tab-icon">{t.icon}</span>
            <span>{t.label}</span>
          </button>
        ))}
        <button type="button" className="tma-tab-add"
          aria-label="Add transaction"
          onClick={() => { setEdit(null); setPayInitial(null); showTransactions(false) }}>
          <span className="tma-tab-add-plus" aria-hidden="true">＋</span>
          <span>Add</span>
        </button>
        {TABS.slice(2).map((t) => (
          <button key={t.id} className={tab === t.id ? 'on' : ''}
            aria-current={tab === t.id ? 'page' : undefined}
            onClick={() => { setReimbOpen(false); setPage('ledger'); if (t.id === 'transactions') showTransactions(true); else setTab(t.id) }}>
            <span className="tma-tab-icon">{t.icon}</span>
            <span>{t.label}</span>
          </button>
        ))}
      </nav>
    </main>
  )
}
