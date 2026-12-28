import { useEffect, useState, type ReactNode } from 'react'
import {
  getMonthlyFlow, type BudgetHealth, type MiniAppSummary,
} from '../../api'
import { idr, signedIdr } from '../../privacy'
import { Bar, Button, Card, EmptyState, Pill } from '../../components/primitives'
import { fmtPct } from './chartMath'
import {
  groupTopSegments, HorizontalStack, StackLegend,
} from '../../StackedChart'
import {
  budgetAllocation, householdFlow, monthlyFlowFallback,
  monthlyFlowView, type MonthlyFlowView,
} from './diagramMath'

// Flow diagrams (V2.2 Phase E): hand-rolled CSS nodes + SVG arrows,
// vertical on mobile, inside the lazy Insights chunk. Every value
// is mask-aware via idr()/signedIdr(); each diagram carries a
// <details> text alternative with the same figures in order.

function Arrow() {
  return (
    <svg className="pl-flow-arrow" viewBox="0 0 24 28" aria-hidden="true"
      focusable="false">
      <path d="M12 2 V20 M5 14 L12 22 L19 14" fill="none"
        stroke="currentColor" strokeWidth="2.5"
        strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

type NodeTone = 'pos' | 'neg' | 'warn' | 'plain' | 'result'

function FlowNode({ label, value, note, tone = 'plain', children }: {
  label: string; value?: string; note?: string
  tone?: NodeTone; children?: ReactNode
}) {
  return (
    <li className={`pl-flow-node pl-flow-${tone}`}>
      <span className="pl-flow-label">{label}</span>
      {value !== undefined && <strong className="pl-flow-value">{value}</strong>}
      {note && <span className="pl-flow-note">{note}</span>}
      {children}
    </li>
  )
}

function FlowList({ label, children }: { label: string; children: ReactNode }) {
  const items = Array.isArray(children) ? children : [children]
  return (
    <ol className="pl-flow" aria-label={label}>
      {items.flatMap((child, i) => i === 0
        ? [child]
        : [<li key={`arrow-${i}`} className="pl-flow-arrow-li"
              aria-hidden="true"><Arrow /></li>, child])}
    </ol>
  )
}

function TextAlternative({ caption, lines }: {
  caption: string; lines: string[]
}) {
  return (
    <details className="pl-ins-details">
      <summary>Text version — {caption}</summary>
      <ol className="pl-flow-text">
        {lines.map((line, i) => <li key={i}>{line}</li>)}
      </ol>
    </details>
  )
}

export function HouseholdDiagram({ data, activeBudget }: {
  data: MiniAppSummary; activeBudget: BudgetHealth | null
}) {
  const flow = householdFlow(data, activeBudget)
  const period = activeBudget?.period
  const empty = !flow.hasIncomeData && flow.buckets.length === 0
    && flow.available === 0
  return (
    <Card title="Household financial flow">
      {empty ? (
        <EmptyState icon="🧭" title="No household flow yet."
          hint="Income, available balance and allocation buckets appear once transactions and budgets exist." />
      ) : (<>
        <p className="pl-ins-hint">
          Scopes differ per node and are labelled — this is a map,
          not one equation. Allocation is intent money, not
          spending, and is never subtracted from available twice.
        </p>
        <FlowList label="Household financial flow diagram">
          <FlowNode tone="pos" label={`Income · ${flow.monthLabel} so far`}
            value={idr(flow.income)}
            note={flow.hasIncomeData
              ? `expense ${idr(flow.expense)} in the same month`
              : 'no income or expense recorded this month yet'} />
          <FlowNode label="Available now"
            value={idr(flow.available)}
            note="liquid, unreserved — same figure as Home" />
          <FlowNode tone="warn" label="Allocation buckets · current budget period"
            value={flow.planned > 0
              ? `${idr(flow.filled)} / ${idr(flow.planned)}`
              : idr(flow.filled)}
            note={period
              ? `${period.start_date} → ${period.end_date}`
              : 'no active budget period'}>
            {flow.buckets.length === 0 ? (
              <span className="pl-flow-note">
                No allocation buckets planned or filled yet.
              </span>
            ) : (
              <ul className="pl-flow-buckets">
                {flow.buckets.map((b) => (
                  <li key={b.id}>
                    <div className="pl-ins-row-head">
                      <span>🟣 {b.name}</span>
                      <strong>{idr(b.filled)}
                        {b.planned > 0
                          ? <span className="pl-flow-note"> / {idr(b.planned)}</span>
                          : <span className="pl-flow-note"> · no plan</span>}
                      </strong>
                    </div>
                    {b.planned > 0 && (
                      <Bar value={b.filled} max={b.planned}
                        over={b.remaining < 0}
                        label={`${b.name} allocation filled ${fmtPct(b.planned > 0 ? (b.filled / b.planned) * 100 : null)}`} />
                    )}
                    <span className="pl-flow-note">
                      {b.remaining >= 0
                        ? `${idr(b.remaining)} still to allocate`
                        : `${idr(-b.remaining)} over plan`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </FlowNode>
          <FlowNode label="Remaining to allocate"
            value={idr(flow.remainingToAllocate)}
            note={flow.planned > 0
              ? `${fmtPct(flow.filledPct)} of planned allocation filled`
              : 'no allocation plan set for this period'} />
          <FlowNode tone="result"
            label={`Result · ${flow.monthLabel} so far`}
            value={`${flow.surplus >= 0 ? 'Surplus' : 'Deficit'} ${idr(Math.abs(flow.surplus))}`}
            note="income − expense; transfers and allocation excluded" />
        </FlowList>
        <TextAlternative caption="household financial flow" lines={[
          `Income ${flow.monthLabel} so far: ${idr(flow.income)} (expense ${idr(flow.expense)}).`,
          `Available now (liquid, unreserved): ${idr(flow.available)}.`,
          flow.buckets.length === 0
            ? 'Allocation buckets: none planned or filled yet.'
            : `Allocation buckets: filled ${idr(flow.filled)} of planned ${idr(flow.planned)} across ${flow.buckets.length} bucket(s): `
              + flow.buckets.map((b) =>
                `${b.name} ${idr(b.filled)}${b.planned > 0 ? ` of ${idr(b.planned)}` : ' (no plan)'}`).join('; ') + '.',
          `Remaining to allocate: ${idr(flow.remainingToAllocate)}.`,
          `Result ${flow.monthLabel} so far: ${flow.surplus >= 0 ? 'surplus' : 'deficit'} ${idr(Math.abs(flow.surplus))}.`,
        ]} />
      </>)}
    </Card>
  )
}

export function MonthlyFlowDiagram({ data, initData }: {
  data: MiniAppSummary; initData: string
}) {
  const [view, setView] = useState<MonthlyFlowView | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let live = true
    setLoading(true)
    getMonthlyFlow(initData)
      .then((flow) => { if (live) { setView(monthlyFlowView(flow)); setError('') } })
      .catch((e: unknown) => {
        if (!live) return
        setView(monthlyFlowFallback(data))
        setError(e instanceof Error ? e.message
          : 'Monthly flow detail is unavailable.')
      })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
    // data is the summary seed for the fallback; refetch only on retry
    // eslint-disable-next-line react-hooks/exhaustive-deps -- data seed only; refetch on retry
  }, [initData, attempt])

  const empty = !loading && (!view
    || (view.income === 0 && view.expense === 0
      && (view.opening ?? 0) === 0 && (view.closing ?? 0) === 0
      && (view.transfersNet ?? 0) === 0))
  return (
    <Card title="Monthly cash flow diagram">
      {loading && <div className="pl-state" role="status" aria-busy="true">
        Loading monthly flow…</div>}
      {!loading && empty && (
        <EmptyState icon="🧭" title="No monthly flow yet."
          hint="Opening, income, expense, transfers and closing appear once accounts and transactions exist." />)}
      {!loading && !empty && view && (<>
        <p className="pl-ins-hint">
          {view.label} so far · available balance (liquid,
          unreserved). Transfers move money between accounts —
          shown separately, never counted as income or expense,
          so they cannot double-count.
        </p>
        {error && (
          <div className="pl-state pl-state-error" role="alert">
            <p>Transfer split unavailable ({error}). Opening and
              closing below come from the summary; transfers are
              marked MISSING, never estimated.</p>
            <Button variant="secondary"
              onClick={() => setAttempt((a) => a + 1)}>↻ Retry</Button>
          </div>)}
        <FlowList label={`Monthly cash flow diagram, ${view.label}`}>
          <FlowNode label={`Opening available · start of ${view.label}`}
            value={view.opening === null ? 'MISSING' : idr(view.opening)}
            note={view.opening === null
              ? 'no previous month snapshot in payload' : undefined} />
          <FlowNode tone="pos" label="Income in"
            value={`+ ${idr(view.income)}`} />
          <FlowNode tone="neg" label="Expense out"
            value={`− ${idr(view.expense)}`} />
          <FlowNode tone="warn" label="Transfers (separate, not income/expense)"
            value={view.transfersNet === null
              ? 'MISSING' : signedIdr(view.transfersNet)}
            note={view.transfersNet === null
              ? 'needs the updated backend; not estimated'
              : `net effect on available · in ${idr(view.transfersIn ?? 0)} · out ${idr(view.transfersOut ?? 0)} · between available accounts nets to zero`} />
          <FlowNode label="Other movements"
            value={view.other === null ? 'MISSING' : signedIdr(view.other)}
            note={view.other === null
              ? 'reconciling residual needs the updated backend'
              : 'repayments, corrections, opening balances, valuations, and income/expense that never touched available accounts (e.g. credit card)'} />
          <FlowNode label="Closing available · now"
            value={view.closing === null ? 'MISSING' : idr(view.closing)}
            note={view.reconciles
              ? 'opening + income − expense + transfers + other = closing ✓'
              : 'equation not claimed while nodes are MISSING'} />
          <FlowNode tone="result" label={`Result · ${view.label} so far`}
            value={view.result === 'balanced'
              ? 'Balanced Rp0'
              : `${view.result === 'surplus' ? 'Surplus' : 'Deficit'} ${idr(Math.abs(view.surplus))}`}
            note="income − expense only; transfers excluded" />
        </FlowList>
        <TextAlternative caption="monthly cash flow" lines={[
          `Opening available at start of ${view.label}: ${view.opening === null ? 'MISSING' : idr(view.opening)}.`,
          `Income in: ${idr(view.income)}. Expense out: ${idr(view.expense)}.`,
          view.transfersNet === null
            ? 'Transfers: MISSING (needs updated backend), never counted as income or expense.'
            : `Transfers net on available: ${signedIdr(view.transfersNet)} (in ${idr(view.transfersIn ?? 0)}, out ${idr(view.transfersOut ?? 0)}), never counted as income or expense.`,
          `Other movements: ${view.other === null ? 'MISSING' : signedIdr(view.other)}.`,
          `Closing available now: ${view.closing === null ? 'MISSING' : idr(view.closing)}.`,
          `Result: ${view.result} ${idr(Math.abs(view.surplus))}.`,
        ]} />
      </>)}
    </Card>
  )
}

export function BudgetAllocationDiagram({ activeBudget }: {
  activeBudget: BudgetHealth | null
}) {
  const alloc = budgetAllocation(activeBudget)
  const period = activeBudget?.period
  return (
    <Card title="Budget allocation diagram">
      {alloc.rows.length === 0 ? (
        <EmptyState icon="🧭" title="No budget allocation yet."
          hint="Category ceilings and actuals appear once a budget period has categories." />
      ) : (<>
        <p className="pl-ins-hint">
          Current budget period{period
            ? ` ${period.start_date} → ${period.end_date}` : ''}.
          Actual includes expense + allocation, matching the
          Budget tab.
        </p>
        {alloc.totalBudget > 0 && (() => {
          const segments = groupTopSegments(
            [...alloc.rows].sort((a, b) => b.allocated - a.allocated)
              .map((r) => ({ name: r.name, amount: r.allocated })))
          return (<>
            <HorizontalStack segments={segments}
              ariaLabel={`Category allocation by ceiling, total ${idr(alloc.totalBudget)}: ${segments.map((a) => `${a.name} ${idr(a.amount)}`).join(', ')}`} />
            <StackLegend items={segments.map((a) => ({
              name: a.name, color: a.color,
              detail: `${idr(a.amount)} · ${fmtPct((a.amount / alloc.totalBudget) * 100)}`,
            }))} />
          </>)
        })()}
        <FlowList label="Budget allocation diagram">
          <FlowNode label="Total budget (category ceilings)"
            value={idr(alloc.totalBudget)}
            note={alloc.overallGap === null
              ? 'no overall limit set'
              : alloc.overallGap >= 0
                ? `overall limit ${idr(alloc.overallLimit)} · ${idr(alloc.overallGap)} not assigned to categories`
                : `overall limit ${idr(alloc.overallLimit)} · categories exceed it by ${idr(-alloc.overallGap)}`} />
          <FlowNode label="Categories" value={idr(alloc.totalActual)}
            note="actual so far, split below">
            <ul className="pl-flow-buckets">
              {alloc.rows.map((r) => (
                <li key={r.id}>
                  <div className="pl-ins-row-head">
                    <span>{r.name}</span>
                    {r.over > 0
                      ? <Pill tone="neg">over by {idr(r.over)}</Pill>
                      : <Pill tone="pos">{idr(r.remaining)} left</Pill>}
                  </div>
                  <Bar value={r.actual} max={r.allocated} over={r.over > 0}
                    label={`${r.name} used ${fmtPct(r.usedPct)} of budget`} />
                  <span className="pl-flow-note">
                    actual {idr(r.actual)} of {idr(r.allocated)}
                    {' '}({fmtPct(r.usedPct)})
                    {r.allocated === 0 ? ' · no ceiling set' : ''}
                  </span>
                </li>
              ))}
            </ul>
          </FlowNode>
          <FlowNode tone="result" label="Remaining across categories"
            value={idr(alloc.totalRemaining)}
            note={alloc.totalOver > 0
              ? `includes ${idr(alloc.totalOver)} over budget in over-limit categories`
              : 'no category is over budget'} />
        </FlowList>
        <TextAlternative caption="budget allocation" lines={[
          `Total budget (category ceilings): ${idr(alloc.totalBudget)}`
            + (alloc.overallGap === null
              ? ', no overall limit set.'
              : `, overall limit ${idr(alloc.overallLimit)}.`),
          ...alloc.rows.map((r) =>
            `${r.name}: actual ${idr(r.actual)} of ${idr(r.allocated)}, `
            + (r.over > 0
              ? `over by ${idr(r.over)}.` : `${idr(r.remaining)} remaining.`)),
          `Remaining across categories: ${idr(alloc.totalRemaining)}.`,
        ]} />
      </>)}
    </Card>
  )
}
