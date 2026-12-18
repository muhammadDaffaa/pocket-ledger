import { describe, expect, it } from 'vitest'
import { computeSafeToSpend } from './safeToSpend'
import type { BudgetHealth } from './api'

const budget = (over: Partial<BudgetHealth> = {}): BudgetHealth => ({
  period: {
    id: 1, start_date: '2026-12-01', end_date: '2026-12-31',
    overall_limit: 0, is_current: true,
  },
  parents: [
    { id: 1, name: 'Food', tx_type: 'EXPENSE', ceiling: 3100000,
      actual: 100000, expense_actual: 100000, remaining: 3000000,
      utilization: 3 },
    { id: 2, name: 'Saving', tx_type: 'ALLOCATION', ceiling: 2000000,
      actual: 2000000, allocation_actual: 2000000, remaining: 0,
      utilization: 100 },
  ],
  ...over,
})

describe('computeSafeToSpend', () => {
  it('mid-period: remaining / days incl today, allocation excluded', () => {
    const r = computeSafeToSpend(budget(), '2026-12-02')
    // remaining 3.000.000 over 30 days (2..31 Dec)
    expect(r).toMatchObject({ state: 'ok', daily: 100000, remaining: 3000000, daysLeft: 30 })
  })

  it('last day: whole remaining is today allowance', () => {
    const r = computeSafeToSpend(budget(), '2026-12-31')
    expect(r).toMatchObject({ state: 'ok', daily: 3000000, daysLeft: 1 })
  })

  it('over budget: daily floored at 0 with over state', () => {
    const b = budget()
    b.parents[0] = { ...b.parents[0], actual: 3200000, expense_actual: 3200000 }
    const r = computeSafeToSpend(b, '2026-12-02')
    expect(r).toMatchObject({ state: 'over', daily: 0, remaining: -100000 })
  })

  it('no ceilings: no number, never fake Rp0', () => {
    const b = budget()
    b.parents[0] = { ...b.parents[0], ceiling: 0 }
    expect(computeSafeToSpend(b, '2026-12-02'))
      .toMatchObject({ state: 'no-ceilings', filled: 0, total: 1 })
  })

  it('overall limit below ceilings caps the basis', () => {
    const b = budget()
    b.period = { ...b.period, overall_limit: 1600000 }
    const r = computeSafeToSpend(b, '2026-12-02')
    // basis 1.600.000 − actual 100.000 = 1.500.000 / 30
    expect(r).toMatchObject({ state: 'ok', daily: 50000, overallCapped: true })
  })

  it('planning-only or missing period: no-period', () => {
    const b = budget()
    b.period = { ...b.period, is_current: false }
    expect(computeSafeToSpend(b, '2026-12-02')).toEqual({ state: 'no-period' })
    expect(computeSafeToSpend(null, '2026-12-02')).toEqual({ state: 'no-period' })
  })
})
