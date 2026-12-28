import type { Dispatch, ReactNode, SetStateAction } from 'react'
import type { BudgetHealth, MiniAppSummary } from '../api'
import { periodDraftKey, saveOverallDraft, savePlanDraft } from '../budgetDrafts'
import { idr } from '../privacy'
import { Collapsible, fmtDate } from '../ui-shared'

type BudgetParent = BudgetHealth['parents'][number]
type BudgetPeriod = NonNullable<MiniAppSummary['budget_periods']>[number]

// Budget tab (G2 extraction from App.tsx). All state stays in App
// and arrives as props; handlers keep their App-side behavior.
export default function BudgetScreen({ data, budgets, sel, env, busy,
  categoriesManualOpen, setCategoriesOpen, openCards, toggleCard,
  expandedParent, ceilingEdit, setCeilingEdit, allocEdit, setAllocEdit,
  planDraftNotice, setPlanDraftNotice, cycleType, setCycleType, anchor,
  setAnchor, overall, setOverall, overallDraftNotice,
  setOverallDraftNotice, goalsCard, pickPeriod, createPeriod,
  toggleParent, removeCategory, savePlan, onSaveBudgetConfig,
  onDeletePeriod }: {
  data: MiniAppSummary
  budgets: BudgetHealth[]
  sel: BudgetHealth | null
  env: string
  busy: string
  categoriesManualOpen: Record<string, boolean>
  setCategoriesOpen: (periodKey: string, open: boolean) => void
  openCards: Record<string, boolean>
  toggleCard: (key: string) => void
  expandedParent: number | null
  ceilingEdit: { id: number; value: string } | null
  setCeilingEdit: Dispatch<SetStateAction<{ id: number; value: string } | null>>
  allocEdit: Record<number, string>
  setAllocEdit: Dispatch<SetStateAction<Record<number, string>>>
  planDraftNotice: string
  setPlanDraftNotice: Dispatch<SetStateAction<string>>
  cycleType: string
  setCycleType: Dispatch<SetStateAction<string>>
  anchor: string
  setAnchor: Dispatch<SetStateAction<string>>
  overall: string
  setOverall: Dispatch<SetStateAction<string>>
  overallDraftNotice: string
  setOverallDraftNotice: Dispatch<SetStateAction<string>>
  goalsCard: ReactNode
  pickPeriod: (budget: BudgetHealth) => void
  createPeriod: (action: 'current' | 'next') => void
  toggleParent: (parent: BudgetParent) => void
  removeCategory: (id: number, name: string) => void
  savePlan: (parent: BudgetParent) => void
  onSaveBudgetConfig: () => void
  onDeletePeriod: (period: BudgetPeriod) => void
}) {
  return (<>
{sel ? (() => {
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
    {budgets.length > 1 && (
      <div className="tma-form">
        <label>Budget period
          <select value={sel.period.id ?? ''}
            onChange={(e) => {
              const b = budgets.find(
                (x) => x.period.id === Number(e.target.value))
              if (b) pickPeriod(b)
            }}>
            {budgets.map((b) => (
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
                    savePlanDraft(env, categoriesKey, b.id, value, allocEdit)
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
                        savePlanDraft(env, categoriesKey, b.id,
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
    : 'none yet'}{sel && !sel.period.is_current
    && <> · ⏭️ Planning {sel.period.start_date} → {sel.period.end_date}</>}
    </>}>
  <div className="tma-row"><span>Active</span>
    <strong className="tma-amt">{data.budget ? `${data.budget.period.start_date} → ${data.budget.period.end_date}` : 'none yet'}</strong></div>
  <div className="tma-row"><span>Cycle</span>
    <strong className="tma-amt">{data.budget_config
      ? (data.budget_config.cycle_type === 'PAYDAY'
        ? `Payday on day ${data.budget_config.payday_anchor}` : 'Calendar month')
      : 'not set'}</strong></div>
  {budgets.length > 1 && (
    <div className="tma-form">
      <label>Planning period
        <select value={sel?.period.id ?? ''}
          onChange={(e) => {
            const b = budgets.find(
              (x) => x.period.id === Number(e.target.value))
            if (b) pickPeriod(b)
          }}>
          {budgets.map((b) => (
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
    {sel && (() => {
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
    {sel && sel.period.overall_limit > 0 && (() => {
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
    <label>Overall limit for {sel
        ? `${sel.period.start_date} → ${sel.period.end_date}`
        : 'this period'} (Rp, 0 = none)
      <input inputMode="numeric" value={overall}
        onChange={(e) => {
          const value = e.target.value.replace(/\D/g, '').slice(0, 12)
          setOverall(value)
          const selNow = sel
          if (selNow) {
            saveOverallDraft(env, periodDraftKey(selNow.period), value)
            setOverallDraftNotice(
              '📝 Unsaved draft — tap Save Budget Config.')
          }
        }}
        placeholder="5000000" /></label>
    {overallDraftNotice && (
      <p className="tma-hint tma-draft-notice" aria-live="polite">📝 {overallDraftNotice}</p>
    )}
    <button className="tma-submit" disabled={busy === 'config'} onClick={onSaveBudgetConfig}>{busy === 'config' ? 'Saving…' : '💾 Save Budget Config'}</button>
    {sel && (
      <button className="tma-secondary" onClick={() => {
        const selNow = sel
        const value = String(
          selNow.parents.reduce((a, b) => a + (b.ceiling || 0), 0))
        setOverall(value)
        saveOverallDraft(env, periodDraftKey(selNow.period), value)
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
                onClick={() => onDeletePeriod(bp)}>🗑️</button>}
        </div>
      ))}
    </>)}
  </div>
</Collapsible>
{goalsCard}
  </>)
}
