// Pure chart math + insight gating for Insights (V2.2 Phase D).
// No rendering here so every figure is unit-testable. Money stays
// integer IDR; percentages are display-only derivations.

import type { BudgetHealth, CashflowBucket, MiniAppSummary } from '../../api'

export type Point = { x: number; y: number }

/** Y domain covering all series, always including zero so a net
 *  line crossing zero is honest. Empty/flat data -> [0, 1]. */
export function yDomain(series: number[][]): { min: number; max: number } {
  const values = series.flat().filter((v) => Number.isFinite(v))
  if (values.length === 0) return { min: 0, max: 1 }
  let min = Math.min(0, ...values)
  let max = Math.max(0, ...values)
  if (min === max) max = min + 1
  const pad = (max - min) * 0.08
  return { min: min - (min < 0 ? pad : 0), max: max + pad }
}

export function scalePoints(
  values: number[], width: number, height: number,
  domain: { min: number; max: number }, padX = 8,
): Point[] {
  const span = domain.max - domain.min || 1
  const inner = Math.max(1, width - padX * 2)
  return values.map((v, i) => ({
    x: values.length === 1
      ? width / 2
      : padX + (i / (values.length - 1)) * inner,
    y: height - ((v - domain.min) / span) * height,
  }))
}

export const linePath = (points: Point[]): string =>
  points.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
    .join(' ')

/** Area under a line down to the zero baseline y. */
export function areaPath(points: Point[], zeroY: number): string {
  if (points.length === 0) return ''
  const first = points[0]
  const last = points[points.length - 1]
  return `${linePath(points)} L${last.x.toFixed(1)},${zeroY.toFixed(1)}`
    + ` L${first.x.toFixed(1)},${zeroY.toFixed(1)} Z`
}

export const zeroY = (
  height: number, domain: { min: number; max: number },
): number => height - ((0 - domain.min) / (domain.max - domain.min || 1)) * height

/** Compact axis money: Rp1,5M / Rp250k / Rp900. Mask-aware
 *  callers pass a formatter; this is the raw compact form. */
export function compactIdr(n: number): string {
  const abs = Math.abs(n)
  const sign = n < 0 ? '-' : ''
  if (abs >= 1_000_000_000) return `${sign}Rp${trim(abs / 1e9)}B`
  if (abs >= 1_000_000) return `${sign}Rp${trim(abs / 1e6)}M`
  if (abs >= 1_000) return `${sign}Rp${trim(abs / 1e3)}k`
  return `${sign}Rp${abs}`
}
const trim = (v: number): string =>
  (Math.round(v * 10) / 10).toString().replace('.', ',')

export const pct = (part: number, whole: number): number | null =>
  whole > 0 ? (part / whole) * 100 : null

export const fmtPct = (v: number | null, digits = 0): string =>
  v === null || !Number.isFinite(v) ? '—' : `${v.toFixed(digits)}%`

export type ExpenseRow = {
  id: number; name: string; amount: number
  sharePct: number | null; budget: number; budgetPct: number | null
}

/** Expense breakdown from budget parents. Allocation/income parents
 *  are not spending; amount is expense_actual (never allocation). */
export function expenseBreakdown(
  budget: BudgetHealth | null | undefined,
): { rows: ExpenseRow[]; total: number } {
  const parents = (budget?.parents ?? []).filter(
    (p) => p.tx_type !== 'ALLOCATION' && p.tx_type !== 'INCOME')
  const amounts = parents.map((p) => ({
    parent: p, amount: Math.max(0, p.expense_actual ?? p.actual ?? 0),
  }))
  const total = amounts.reduce((a, r) => a + r.amount, 0)
  const rows = amounts
    .filter((r) => r.amount > 0 || (r.parent.ceiling ?? 0) > 0)
    .map((r) => ({
      id: r.parent.id, name: r.parent.name, amount: r.amount,
      sharePct: pct(r.amount, total),
      budget: r.parent.ceiling ?? 0,
      budgetPct: pct(r.amount, r.parent.ceiling ?? 0),
    }))
    .sort((a, b) => b.amount - a.amount)
  return { rows, total }
}

export type BudgetRow = {
  id: number; name: string; actual: number; allocated: number
  remaining: number; over: number; usedPct: number | null
}

/** Budget utilization: actual (expense + allocation, matching the
 *  Budget tab) vs ceiling. remaining is negative when over. */
export function budgetUtilization(
  budget: BudgetHealth | null | undefined,
): BudgetRow[] {
  return (budget?.parents ?? [])
    .filter((p) => (p.ceiling ?? 0) > 0 || (p.actual ?? 0) > 0)
    .map((p) => {
      const actual = p.actual ?? 0
      const allocated = p.ceiling ?? 0
      return {
        id: p.id, name: p.name, actual, allocated,
        remaining: allocated - actual,
        over: Math.max(0, actual - allocated),
        usedPct: pct(actual, allocated),
      }
    })
    .sort((a, b) => (b.usedPct ?? -1) - (a.usedPct ?? -1))
}

export type SavingsRow = {
  id: number; name: string; target: number; current: number
  remaining: number; progressPct: number | null
}

export function savingsProgress(
  goals: MiniAppSummary['goals'],
): SavingsRow[] {
  return goals.map((g) => {
    const target = g.target_amount ?? 0
    const current = g.current_saved ?? g.current_amount ?? 0
    return {
      id: g.id, name: g.name, target, current,
      remaining: Math.max(0, target - current),
      progressPct: target > 0
        ? (g.progress_percent ?? pct(current, target))
        : null,
    }
  })
}

export type MomInsight =
  | { kind: 'insufficient'; fullMonths: number }
  | { kind: 'ready'; fullMonths: number; label: string
      incomePct: number | null; expensePct: number | null
      netPct: number | null }

/** Full months = completed (not partial) buckets that actually
 *  carry data. Pre-app zero buckets are not history and never
 *  count toward the gate. */
export function fullMonthsWithData(buckets: CashflowBucket[]): number {
  return buckets.filter(
    (b) => !b.is_partial && (b.income > 0 || b.expense > 0)).length
}

const changePct = (cur: number, prev: number): number | null =>
  prev !== 0 ? ((cur - prev) / Math.abs(prev)) * 100 : null

/** MoM insight gate: only with >= 3 full months of data, comparing
 *  the last two full months. Otherwise an honest insufficient-data
 *  state — never a fabricated trend from a partial month. */
export function momInsight(buckets: CashflowBucket[]): MomInsight {
  const full = buckets.filter(
    (b) => !b.is_partial && (b.income > 0 || b.expense > 0))
  if (full.length < 3) {
    return { kind: 'insufficient', fullMonths: full.length }
  }
  const cur = full[full.length - 1]
  const prev = full[full.length - 2]
  return {
    kind: 'ready', fullMonths: full.length, label: cur.label,
    incomePct: changePct(cur.income, prev.income),
    expensePct: changePct(cur.expense, prev.expense),
    netPct: changePct(cur.net, prev.net),
  }
}

export const signedPct = (v: number | null): string =>
  v === null || !Number.isFinite(v)
    ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(0)}%`

/** Thin x labels so 30 daily buckets stay readable. */
export function labelEvery(count: number, maxLabels = 6): number {
  return Math.max(1, Math.ceil(count / maxLabels))
}

export type ExpenseBucketLike = {
  label: string; total: number; is_partial?: boolean
}

export type CycleDelta =
  | { kind: 'insufficient'; fullCycles: number }
  | { kind: 'ready'; fullCycles: number; label: string
      pct: number | null }

/** Cycle-over-cycle expense delta gate: only with >= 3 full
 *  (completed, expense-carrying) cycles, comparing the last two
 *  full cycles. The partial current cycle never counts, and
 *  pre-app zero cycles are not history. */
export function expenseCycleDelta(
  buckets: ExpenseBucketLike[],
): CycleDelta {
  const full = buckets.filter((b) => !b.is_partial && b.total > 0)
  if (full.length < 3) {
    return { kind: 'insufficient', fullCycles: full.length }
  }
  const cur = full[full.length - 1]
  const prev = full[full.length - 2]
  return {
    kind: 'ready', fullCycles: full.length, label: cur.label,
    pct: prev.total !== 0
      ? ((cur.total - prev.total) / Math.abs(prev.total)) * 100
      : null,
  }
}
