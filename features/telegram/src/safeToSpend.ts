import type { BudgetHealth } from './api'

export type SafeToSpend =
  | { state: 'no-period' }
  | { state: 'no-ceilings'; filled: number; total: number }
  | {
      state: 'ok' | 'over'
      daily: number
      remaining: number
      daysLeft: number
      basis: number
      ceilingsTotal: number
      expenseActual: number
      overallCapped: boolean
      filled: number
      total: number
    }

/** Daily safe-to-spend for the ACTIVE budget period (P0 phase 1).
 *  (expense ceilings − expense actual) ÷ days remaining incl. today.
 *  Allocation ceilings/actuals are intent money, never spending, so
 *  they are excluded. A set overall limit below the ceilings total
 *  caps the basis. No ceilings → no number (never a fake Rp0). */
export function computeSafeToSpend(
  budget: BudgetHealth | null | undefined,
  todayIso: string,
): SafeToSpend {
  if (!budget || !budget.period.is_current) return { state: 'no-period' }
  const expenseParents = budget.parents.filter(
    (b) => b.tx_type !== 'ALLOCATION' && b.tx_type !== 'INCOME')
  const ceilingsTotal = expenseParents.reduce((a, b) => a + (b.ceiling || 0), 0)
  const filled = expenseParents.filter((b) => b.ceiling > 0).length
  if (ceilingsTotal <= 0) {
    return { state: 'no-ceilings', filled, total: expenseParents.length }
  }
  const expenseActual = expenseParents.reduce(
    (a, b) => a + (b.expense_actual ?? b.actual ?? 0), 0)
  const overall = budget.period.overall_limit || 0
  const overallCapped = overall > 0 && overall < ceilingsTotal
  const basis = overallCapped ? overall : ceilingsTotal
  const remaining = basis - expenseActual
  const end = new Date(`${budget.period.end_date}T00:00:00Z`).getTime()
  const today = new Date(`${todayIso}T00:00:00Z`).getTime()
  const daysLeft = Math.max(1, Math.round((end - today) / 86_400_000) + 1)
  return {
    state: remaining < 0 ? 'over' : 'ok',
    daily: remaining > 0 ? Math.floor(remaining / daysLeft) : 0,
    remaining,
    daysLeft,
    basis,
    ceilingsTotal,
    expenseActual,
    overallCapped,
    filled,
    total: expenseParents.length,
  }
}
