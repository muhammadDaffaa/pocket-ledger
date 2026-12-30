import { useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import type { BudgetHealth, MiniAppSummary } from '../api'
import { periodDraftKey, saveOverallDraft, savePlanDraft } from '../budgetDrafts'
import { Bar, Button, Card, EmptyState, Pill, Row } from '../components'
import { idr } from '../privacy'
import { fmtDate } from '../ui-shared'
import { Icon } from '../components/icons'
import { CategoryChip, categoryVisual } from '../category-visual'
import {
  groupTopSegments, HorizontalStack, StackLegend,
} from '../StackedChart'

type BudgetParent = BudgetHealth['parents'][number]
type BudgetPeriod = NonNullable<MiniAppSummary['budget_periods']>[number]

// Budget tab (G2 extraction, G6 rebuilt on pl- core components).
// All state stays in App and arrives as props; handlers keep their
// App-side behavior. Ceiling rule: any subcategory > 0 locks the
// ceiling to the exact subcategory total; manual only when all zero.
const fmtRange = (a: string, b: string) => `${fmtDate(a)} → ${fmtDate(b)}`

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
  const [detailsOpen, setDetailsOpen] = useState(false)
  const periodSelect = (label: string) => (
    <div className="pl-form">
      <label className="pl-field">{label}
        <select value={sel?.period.id ?? ''}
          onChange={(e) => {
            const b = budgets.find(
              (x) => x.period.id === Number(e.target.value))
            if (b) pickPeriod(b)
          }}>
          {budgets.map((b) => (
            <option key={b.period.id} value={b.period.id}>
              {b.period.is_current ? 'Active · ' : 'Planned · '}
              {fmtRange(b.period.start_date, b.period.end_date)}
            </option>
          ))}
        </select></label>
    </div>
  )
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
  <Card>
    <h2 className="pl-budget-title"> Budget · {fmtRange(sel.period.start_date, sel.period.end_date)}
      {sel.period.is_current
        ? <Pill tone="pos">active</Pill>
        : <Pill>planned</Pill>}</h2>
    {budgets.length > 1 && periodSelect('Budget period')}
    {!sel.period.is_current && (
      <p className="pl-hint pl-muted">Not started.</p>
    )}
    <div className="pl-budget-summary" aria-label="Budget versus actual summary">
      <Row label="Remaining"
        value={<span className={`pl-budget-remaining ${remaining < 0 ? 'pl-neg' : 'pl-pos'}`}>{idr(remaining)}</span>} />
      {basis > 0 && (
        <p className="pl-budget-status">
          {actualTotal > basis
            ? <Pill tone="neg"> Exceeded ceiling</Pill>
            : usedPct >= 80
              ? <Pill tone="warn">Approaching ceiling</Pill>
              : <Pill tone="pos">Healthy</Pill>}
          <span className="pl-muted pl-hint">
            {usedPct.toFixed(0)}% used · {idr(actualTotal)} of {idr(basis)}</span>
        </p>)}
      {basis > 0 && (
        <Bar value={actualTotal} max={basis} over={actualTotal > basis}
          warn={usedPct >= 80}
          label={`Actual spending is ${usedPct.toFixed(0)} percent of the budget`} />
      )}
      {basis <= 0 && <p className="pl-hint pl-muted">No limit set.</p>}
      {totalCeiling > 0 ? (() => {
        const alloc = groupTopSegments(
          [...sel.parents].sort((a, b) => b.ceiling - a.ceiling)
            .map((b) => ({ name: b.name, amount: b.ceiling })))
        return (
          <div className="pl-budget-alloc">
            <p className="pl-hint pl-muted">
              Category allocation · ceilings {idr(totalCeiling)}
              {' '}(top 5 + Other)</p>
            <HorizontalStack segments={alloc}
              ariaLabel={`Category allocation by ceiling, total ${idr(totalCeiling)}: ${alloc.map((a) => `${a.name} ${idr(a.amount)}`).join(', ')}`} />
            <StackLegend items={alloc.map((a) => ({
              name: a.name, color: a.color,
              detail: `${idr(a.amount)} · ${Math.round((a.amount / totalCeiling) * 100)}%`,
            }))} />
          </div>
        )
      })() : (
        <p className="pl-hint pl-muted">
          Category allocation appears once ceilings are set.</p>
      )}
      <button type="button" className="pl-home-collapse-head"
        aria-expanded={detailsOpen}
        onClick={() => setDetailsOpen((v) => !v)}>
        <span className="pl-home-collapse-title">Details</span>
        <span className="pl-home-collapse-action">
          {detailsOpen ? 'Close ▾' : 'Open ▸'}</span>
      </button>
      {detailsOpen && (<>
        <Row label="Overall limit"
          value={overallLimit > 0 ? idr(overallLimit) : 'not set'} />
        <Row label={`Category ceilings (${filled}/${sel.parents.length})`}
          value={idr(totalCeiling)} />
        <Row label=" Spent" value={idr(expenseActual)} />
        <Row label=" Allocated" value={idr(allocationActual)} />
        <p className="pl-hint pl-muted">
          {overallLimit > 0
            ? (unallocated >= 0
              ? <>unallocated <strong className="pl-pos">{idr(unallocated)}</strong></>
              : <> over-allocated <strong className="pl-neg">{idr(-unallocated)}</strong></>)
            : 'overall limit not set'}
        </p>
      </>)}
    </div>
    {planning && !planning.has_active && planning.active_start_date && (
      <Button className="pl-btn-full" disabled={busy === 'period'}
        onClick={() => createPeriod('current')}>
        {busy === 'period' ? 'Saving…' : `Create active period ${fmtDate(planning.active_start_date)} → ${fmtDate(planning.active_end_date ?? '')}`}
      </Button>
    )}
    {planning?.can_create_next && planning.next_start_date ? (
      <Button variant="secondary" className="pl-btn-full"
        disabled={busy === 'period'}
        onClick={() => createPeriod('next')}>
        {busy === 'period' ? 'Saving…' : `Create next payday cycle ${fmtDate(planning.next_start_date)} → ${fmtDate(planning.next_end_date ?? '')} (copy ceilings) · planning ${planning.future_count}/${planning.max_future}`}
      </Button>
    ) : planning && planning.future_count >= planning.max_future ? (
      <p className="pl-hint pl-muted">Planning {planning.future_count}/{planning.max_future} — max.</p>
    ) : null}
    {!categoriesOpen && <Button className="pl-btn-full"
      aria-expanded={categoriesOpen} aria-controls="budget-categories-list"
      onClick={() => {
        setCategoriesOpen(categoriesKey, true)
        document.getElementById('budget-categories-head')
          ?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
      }}>
       {filled === 0 ? 'Set' : 'Edit'} category ceilings ({filled}/{sel.parents.length} filled)
    </Button>}
    <button type="button" id="budget-categories-head"
      className="pl-budget-categories-head"
      aria-expanded={categoriesOpen} aria-controls="budget-categories-list"
      onClick={() => setCategoriesOpen(categoriesKey, !categoriesOpen)}>
      <span className="pl-budget-categories-title"> Categories · {filled}/{sel.parents.length} ceilings</span>
      <span className="pl-home-collapse-action">{categoriesOpen ? 'Close ▾' : 'Open ▸'}</span>
    </button>
    {categoriesOpen && (<div id="budget-categories-list">
                      {sel.parents.map((b) => {
      const over = b.ceiling > 0 && b.actual > b.ceiling
      const pct = b.ceiling > 0 ? Math.min(100, (b.actual / b.ceiling) * 100) : 0
      const approaching = !over && b.ceiling > 0 && pct >= 80
      const left = b.ceiling - b.actual
      const editAllocTotal = expandedParent === b.id
        ? (b.children ?? []).reduce((a, c) =>
            a + (Number(String(allocEdit[c.id] ?? '').replace(/\D/g, '')) || 0), 0)
        : 0
      return (
        <div key={b.id} className="pl-budget-cat">
          <div className="pl-budget-cat-head">
            <CategoryChip name={b.name} size={36} />
            <button type="button" className="pl-budget-cat-name"
              aria-expanded={expandedParent === b.id}
              onClick={() => toggleParent(b)}>
              {expandedParent === b.id ? '▾ ' : '▸ '}{b.tx_type === 'ALLOCATION' ? ' ' : ''}{b.name}
              {(b.children?.length ?? 0) > 0 &&
                <small className="pl-muted"> · {b.children!.length} sub</small>}
            </button>
            <strong className={`pl-amt ${over ? 'pl-neg' : ''}`}>
              {b.ceiling > 0
                ? (over ? ` ${idr(left)}` : `${idr(left)} left`)
                : <span className="pl-muted">no ceiling</span>}
            </strong>
            <button type="button" className="pl-icon-btn"
              aria-label={`Delete category ${b.name}`}
              onClick={() => removeCategory(b.id, b.name)}><Icon name="trash" size={18} /></button>
          </div>
          {b.ceiling > 0 ? (<>
            <Bar value={b.actual} max={b.ceiling} over={over} warn={approaching}
              color={categoryVisual(b.name).bar}
              label={`${b.name} ${b.tx_type === 'ALLOCATION' ? 'allocated' : 'spent'} ${pct.toFixed(0)} percent of ceiling`} />
            <p className="pl-hint pl-muted">
              {over
                ? <> over by <strong className="pl-neg">{idr(-left)}</strong> · </>
                : approaching
                  ? <> approaching ceiling · </>
                  : null}
              {b.tx_type === 'ALLOCATION' ? 'allocated' : 'spent'}{' '}
              {idr(b.actual)} of {idr(b.ceiling)} · {pct.toFixed(0)}% used
            </p>
          </>) : b.actual > 0 ? (
            <p className="pl-hint pl-muted">
               {b.tx_type === 'ALLOCATION' ? 'allocated' : 'spent'} {idr(b.actual)} with no ceiling set{' '}
              <button type="button" className="pl-budget-pill-btn"
                aria-label={`Set ceiling for ${b.name}`}
                onClick={() => {
                  if (expandedParent !== b.id) toggleParent(b)
                }}>Set ceiling</button>
            </p>
          ) : null}
          {expandedParent === b.id && (b.children?.length ?? 0) > 0 && (
            <p className="pl-hint pl-muted">
               Allocated to subcategories {idr(b.allocated ?? 0)}
              {b.ceiling > 0 && <> · unallocated{' '}
                <strong className={(b.unallocated ?? 0) < 0 ? 'pl-neg' : 'pl-pos'}>
                  {idr(b.unallocated ?? 0)}</strong></>}
            </p>)}
          {expandedParent === b.id && ceilingEdit?.id === b.id && (
            <div className="pl-form pl-budget-edit">
              {planDraftNotice && (
                <p className="pl-hint" aria-live="polite"> {planDraftNotice}</p>
              )}
              <label className="pl-field">Ceiling {b.name} (Rp{editAllocTotal > 0 ? ', auto = subcategory total, locked' : ', manual'})
                <input inputMode="numeric" disabled={editAllocTotal > 0}
                  value={editAllocTotal > 0 ? String(editAllocTotal) : ceilingEdit.value}
                  onChange={(e) => {
                    const value = e.target.value.replace(/\D/g, '')
                    setCeilingEdit({ id: b.id, value })
                    savePlanDraft(env, categoriesKey, b.id, value, allocEdit)
                    setPlanDraftNotice('Unsaved draft — tap Save.')
                  }}
                  placeholder={editAllocTotal > 0 ? `auto ${editAllocTotal}` : '500000'} /></label>
              {editAllocTotal > 0 && (
                <p className="pl-hint" aria-live="polite"> Ceiling = subcategory total <strong>{idr(editAllocTotal)}</strong> — zero all for manual.</p>
              )}
              {(b.children?.length ?? 0) === 0 ? (
                <p className="pl-hint pl-muted">No subcategories — add in Settings.</p>
              ) : (<>
                <p className="pl-hint pl-muted">Subcategories:</p>
                {b.children!.map((c) => (
                  <label key={c.id} className="pl-field">
                    <span className="pl-budget-sub-row">↳ {c.tx_type === 'ALLOCATION' ? ' ' : ''}{c.name}
                      <button type="button" className="pl-icon-btn"
                        aria-label={`Delete subcategory ${c.name}`}
                        onClick={(e) => { e.preventDefault(); removeCategory(c.id, c.name) }}><Icon name="trash" size={18} /></button>
                      {c.allocated > 0
                        ? <small className="pl-muted">· {idr(c.allocated - c.actual)} left · used {idr(c.actual)} of {idr(c.allocated)}</small>
                        : c.actual > 0
                          ? <small className="pl-muted">· used {idr(c.actual)} · no allocation</small>
                          : null}
                    </span>
                    <input inputMode="numeric" value={allocEdit[c.id] ?? ''}
                      onChange={(e) => {
                        const next = { ...allocEdit,
                          [c.id]: e.target.value.replace(/\D/g, '') }
                        setAllocEdit(next)
                        savePlanDraft(env, categoriesKey, b.id,
                          ceilingEdit?.value ?? '', next)
                        setPlanDraftNotice('Unsaved draft — tap Save.')
                      }}
                      placeholder="0" /></label>
                ))}
              </>)}
              <Button className="pl-btn-full" disabled={busy === 'plan'}
                onClick={() => savePlan(b)}>
                {busy === 'plan' ? 'Saving…' : 'Save Ceiling + Allocations'}</Button>
            </div>
          )}
        </div>
      )
    })}
    </div>)}
  </Card>
  )
})() : (
  <Card>
    <EmptyState title="No period yet."
      action={<Button className="pl-btn-full" disabled={busy === 'period'}
        onClick={() => createPeriod('current')}>
        {busy === 'period' ? 'Saving…' : 'Create first budget period'}
      </Button>} />
  </Card>
)}
<Card>
  <button type="button" className="pl-home-collapse-head"
    aria-expanded={!!openCards.cycle}
    onClick={() => toggleCard('cycle')}>
    <span className="pl-home-collapse-title"> Budget Cycle</span>
    <span className="pl-home-collapse-action">{openCards.cycle ? 'Close ▾' : 'Open ▸'}</span>
  </button>
  {!openCards.cycle && (
    <p className="pl-hint pl-muted"> Active {data.budget
      ? fmtRange(data.budget.period.start_date, data.budget.period.end_date)
      : 'none yet'}{sel && !sel.period.is_current
      && <> · Planning {fmtRange(sel.period.start_date, sel.period.end_date)}</>}
    </p>)}
  {!!openCards.cycle && (<div className="pl-home-collapse-body">
  <Row label="Active"
    value={data.budget ? fmtRange(data.budget.period.start_date, data.budget.period.end_date) : 'none yet'} />
  <Row label="Cycle"
    value={data.budget_config
      ? (data.budget_config.cycle_type === 'PAYDAY'
        ? `Payday on day ${data.budget_config.payday_anchor}` : 'Calendar month')
      : 'not set'} />
  {budgets.length > 1 && periodSelect('Planning period')}
  <div className="pl-form">
    <label className="pl-field">Cycle type
      <select value={cycleType} onChange={(e) => setCycleType(e.target.value)}>
        <option value="CALENDAR_MONTH"> Calendar month</option>
        <option value="PAYDAY"> Payday</option>
      </select></label>
    {cycleType === 'PAYDAY' && (
      <label className="pl-field">Payday date (1-28)
        <input inputMode="numeric" value={anchor}
          onChange={(e) => setAnchor(e.target.value.replace(/\D/g, '').slice(0, 2))} /></label>)}
    {sel && (() => {
          const allocated = sel.parents.reduce((a, b) => a + (b.ceiling || 0), 0)
      const limit = sel.period.overall_limit || 0
      const unalloc = limit - allocated
      return <p className="pl-hint pl-muted">
         Total category ceilings: <strong>{idr(allocated)}</strong>
        {limit > 0
          ? unalloc >= 0
            ? <> · unallocated <strong className="pl-pos">{idr(unalloc)}</strong></>
            : <> ·  <strong className="pl-neg">over-allocated {idr(-unalloc)}</strong></>
          : ' · overall limit not set'}
      </p>
    })()}
    {sel && sel.period.overall_limit > 0 && (() => {
          const allocated = sel.parents.reduce((a, b) => a + (b.ceiling || 0), 0)
      const limit = sel.period.overall_limit
      const pct = Math.min(100, (allocated / limit) * 100)
      return (
        <div>
          <Bar value={allocated} max={limit} over={allocated > limit}
            label={`Allocated ${idr(allocated)} of ${idr(limit)}`} />
          <p className="pl-hint pl-muted">Allocated {pct.toFixed(0)}% · unallocated {idr(Math.max(0, limit - allocated))}</p>
        </div>
      )
    })()}
    <label className="pl-field">Overall limit for {sel
        ? fmtRange(sel.period.start_date, sel.period.end_date)
        : 'this period'} (Rp, 0 = none)
      <input inputMode="numeric" value={overall}
        onChange={(e) => {
          const value = e.target.value.replace(/\D/g, '').slice(0, 12)
          setOverall(value)
          const selNow = sel
          if (selNow) {
            saveOverallDraft(env, periodDraftKey(selNow.period), value)
            setOverallDraftNotice(
              'Unsaved draft — tap Save Budget Config.')
          }
        }}
        placeholder="5000000" /></label>
    {overallDraftNotice && (
      <p className="pl-hint" aria-live="polite"> {overallDraftNotice}</p>
    )}
    <Button className="pl-btn-full" disabled={busy === 'config'}
      onClick={onSaveBudgetConfig}>
      {busy === 'config' ? 'Saving…' : 'Save Budget Config'}</Button>
    {sel && (
      <Button variant="secondary" className="pl-btn-full"
        onClick={() => {
          const selNow = sel
          const value = String(
            selNow.parents.reduce((a, b) => a + (b.ceiling || 0), 0))
          setOverall(value)
          saveOverallDraft(env, periodDraftKey(selNow.period), value)
          setOverallDraftNotice(
            'Unsaved draft — tap Save Budget Config.')
        }}>
         Auto-fill = total category ceilings
      </Button>)}
                      {(data.budget_periods?.length ?? 0) > 0 && (<>
      <p className="pl-hint pl-muted"> Periods</p>
      {data.budget_periods!.map((bp) => (
        <div className="pl-budget-period-row" key={bp.id}>
          <span className="pl-budget-period-name">{fmtRange(bp.start_date, bp.end_date)}
            {bp.is_current
              ? <small className="pl-pos"> · active</small>
              : <small className="pl-muted"> · {bp.tx_count} transactions</small>}
          </span>
          {bp.is_current
            ? <span className="pl-muted" aria-label="Active period is locked"></span>
            : <button type="button" className="pl-icon-btn"
                aria-label={`Delete budget period ${bp.start_date}`}
                onClick={() => onDeletePeriod(bp)}><Icon name="trash" size={18} /></button>}
        </div>
      ))}
    </>)}
  </div>
  </div>)}
</Card>
{goalsCard}
  </>)
}
