import type { BudgetHealth, MiniAppSummary } from './api'

// Extracted from App.tsx (UI v2 Fase 1 split). Pure selection only;
// no write logic, no second calculation of backend figures.
export function planningBudgets(d: MiniAppSummary | null): BudgetHealth[] {
  if (!d) return []
  if (d.budgets && d.budgets.length > 0) return d.budgets
  return d.budget ? [d.budget] : []
}

export function selectedBudgetFrom(d: MiniAppSummary | null,
  preferPeriodId?: number | null): BudgetHealth | null {
  const list = planningBudgets(d)
  return list.find((b) => b.period.id === preferPeriodId)
    ?? list.find((b) => b.period.is_current) ?? list[0] ?? null
}
