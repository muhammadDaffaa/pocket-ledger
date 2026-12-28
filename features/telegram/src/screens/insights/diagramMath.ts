// Pure diagram math for Insights flow diagrams (V2.2 Phase E).
// Every figure derives from existing payloads (summary + active
// budget) except the monthly transfer split, which comes from the
// additive read-only /insights/monthly-flow endpoint. Scopes are
// labelled in the UI; no conservation is implied where periods
// differ (calendar-month income vs available-now vs budget cycle).

import type { BudgetHealth, MiniAppSummary, MonthlyFlow } from '../../api'
import { budgetUtilization, pct, type BudgetRow } from './chartMath'

export type AllocationBucket = {
  id: string; name: string; filled: number; planned: number
  remaining: number
}

export type HouseholdFlow = {
  monthLabel: string; income: number; expense: number
  surplus: number; available: number
  buckets: AllocationBucket[]
  filled: number; planned: number
  remainingToAllocate: number
  filledPct: number | null
  hasIncomeData: boolean
}

/** Allocation buckets mirror the Home Allocation card exactly:
 *  ALLOCATION parents (planned = ceiling) plus ALLOCATION children
 *  (planned = child allocation), filled = tagged-transfer actual.
 *  Allocation money is intent, never spending, and is NOT
 *  subtracted from available again — a filled transfer already
 *  moved the money (reserved destinations leave available). */
export function allocationBuckets(
  budget: BudgetHealth | null | undefined,
): AllocationBucket[] {
  return (budget?.parents ?? []).flatMap((b) => [
    ...(b.tx_type === 'ALLOCATION'
      ? [{ id: `p${b.id}`, name: b.name,
           filled: b.allocation_actual ?? b.actual ?? 0,
           planned: b.ceiling ?? 0 }]
      : []),
    ...(b.children ?? [])
      .filter((c) => c.tx_type === 'ALLOCATION')
      .map((c) => ({ id: `c${c.id}`, name: `${b.name} / ${c.name}`,
                     filled: c.actual ?? 0, planned: c.allocated ?? 0 })),
  ])
    .filter((r) => r.planned > 0 || r.filled !== 0)
    .map((r) => ({ ...r, remaining: r.planned - r.filled }))
    .sort((a, b) => b.planned - a.planned || b.filled - a.filled)
}

export function householdFlow(
  data: MiniAppSummary,
  budget: BudgetHealth | null | undefined,
): HouseholdFlow {
  const month = data.monthly[data.monthly.length - 1]
  const buckets = allocationBuckets(budget)
  const filled = buckets.reduce((a, r) => a + r.filled, 0)
  const planned = buckets.reduce((a, r) => a + r.planned, 0)
  const income = month?.income ?? 0
  const expense = month?.expense ?? 0
  return {
    monthLabel: month?.label ?? '',
    income, expense, surplus: income - expense,
    available: data.position.available_balance,
    buckets, filled, planned,
    remainingToAllocate: planned - filled,
    filledPct: pct(filled, planned),
    hasIncomeData: income > 0 || expense > 0,
  }
}

export type MonthlyFlowView = {
  label: string
  opening: number | null
  income: number; expense: number; surplus: number
  transfersNet: number | null
  transfersIn: number | null
  transfersOut: number | null
  other: number | null
  closing: number | null
  /** True only when every node is present and the equation holds. */
  reconciles: boolean
  result: 'surplus' | 'deficit' | 'balanced'
}

/** Monthly flow from the endpoint payload. The server guarantees
 *  closing = opening + income - expense + transfers + other;
 *  reconciles re-checks it so a drifted payload is never drawn as
 *  an equation. Transfers never enter surplus. */
export function monthlyFlowView(flow: MonthlyFlow): MonthlyFlowView {
  const surplus = flow.income - flow.expense
  return {
    label: flow.label,
    opening: flow.opening_available,
    income: flow.income, expense: flow.expense, surplus,
    transfersNet: flow.transfers_net,
    transfersIn: flow.transfers_in,
    transfersOut: flow.transfers_out,
    other: flow.other_movements,
    closing: flow.closing_available,
    reconciles: flow.closing_available === flow.opening_available
      + flow.income - flow.expense
      + flow.transfers_net + flow.other_movements,
    result: surplus > 0 ? 'surplus' : surplus < 0 ? 'deficit' : 'balanced',
  }
}

/** Fallback when the endpoint is unavailable (older backend):
 *  opening/closing from summary monthly snapshots, transfers and
 *  other MISSING (null) — never estimated from the residual. */
export function monthlyFlowFallback(
  data: MiniAppSummary,
): MonthlyFlowView | null {
  const month = data.monthly[data.monthly.length - 1]
  if (!month) return null
  const prev = data.monthly[data.monthly.length - 2]
  const surplus = month.income - month.expense
  return {
    label: month.label,
    opening: prev?.available_balance ?? null,
    income: month.income, expense: month.expense, surplus,
    transfersNet: null, transfersIn: null, transfersOut: null,
    other: null,
    closing: month.available_balance ?? data.position.available_balance,
    reconciles: false,
    result: surplus > 0 ? 'surplus' : surplus < 0 ? 'deficit' : 'balanced',
  }
}

export type BudgetAllocation = {
  rows: BudgetRow[]
  totalBudget: number; totalActual: number
  totalRemaining: number; totalOver: number
  overallLimit: number
  /** Category ceilings vs overall limit gap, when a limit is set. */
  overallGap: number | null
}

export function budgetAllocation(
  budget: BudgetHealth | null | undefined,
): BudgetAllocation {
  const rows = budgetUtilization(budget)
    .sort((a, b) => b.allocated - a.allocated || b.actual - a.actual)
  const totalBudget = rows.reduce((a, r) => a + r.allocated, 0)
  const totalActual = rows.reduce((a, r) => a + r.actual, 0)
  const overallLimit = budget?.period.overall_limit ?? 0
  return {
    rows,
    totalBudget, totalActual,
    totalRemaining: totalBudget - totalActual,
    totalOver: rows.reduce((a, r) => a + r.over, 0),
    overallLimit,
    overallGap: overallLimit > 0 ? overallLimit - totalBudget : null,
  }
}
