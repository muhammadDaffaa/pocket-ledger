import { describe, expect, it } from 'vitest'
import type { MiniAppSummary } from './api'
import { deriveSetup } from './setupChecklist'

const parent = (id: number, name: string, ceiling: number,
  tx_type = 'EXPENSE') => ({
  id, name, tx_type, ceiling, actual: 0, remaining: ceiling,
  utilization: null, children: [],
})

function summary(over: Partial<MiniAppSummary> = {}): MiniAppSummary {
  return {
    environment: 'test', user: { first_name: 'Alex' },
    position: {
      available_balance: 0, tracked_assets: 0,
      tracked_liabilities: 0, tracked_net_worth: 0,
      asset_accounts: [
        { account_id: 1, name: 'BCA', balance_as_of: 100_000,
          currency: 'IDR', opening_balance: 100_000, movement_count: 3 },
        { account_id: 2, name: 'KAS FISIK', balance_as_of: 0,
          currency: 'IDR', opening_balance: 0, movement_count: 0 },
        { account_id: 3, name: 'US Stock', balance_as_of: 0,
          currency: 'USD', opening_balance: 0, movement_count: 0 },
        { account_id: 4, name: 'Spent To Zero', balance_as_of: 0,
          currency: 'IDR', opening_balance: 0, movement_count: 2 },
        { account_id: 5, name: 'Legacy Payload', balance_as_of: 0,
          currency: 'IDR' },
      ],
      liability_accounts: [],
    },
    budget: null,
    budgets: [
      { period: { id: 10, start_date: '2026-11-25',
          end_date: '2026-12-24', overall_limit: 0, is_current: true },
        parents: [parent(1, 'Food', 0)] },
      { period: { id: 11, start_date: '2026-12-25',
          end_date: '2027-01-24', overall_limit: 0, is_current: false },
        parents: [
          parent(1, 'Core Living', 2_990_190),
          parent(2, 'Food', 0), parent(3, 'Groceries', 0),
          parent(4, 'Health', 0), parent(5, 'Lifestyle', 0),
          parent(6, 'Financial Allocation', 0, 'ALLOCATION'),
        ] },
    ],
    goals: [], monthly: [], recent: [],
    recurring: {
      period_start: '2026-12-01', period_end: '2026-12-31',
      today: '2026-12-19', total_period: 0, total_remaining: 0,
      remaining_count: 0, remaining_items: [], days: [],
      items: [
        { id: 1, name: 'CC BCA — maks bayar', amount: 4_185_669,
          due_day: 3, start_date: '2027-01-03', end_date: '2027-01-03',
          category_id: null, category_name: null,
          account_name: 'CC BCA', occurrences: [], next_due: null },
        { id: 2, name: 'Cicilan mobil', amount: 3_210_000, due_day: 25,
          start_date: null, end_date: null, category_id: null,
          category_name: null, account_name: 'Car Debt',
          occurrences: [], next_due: null },
      ],
    },
    ...over,
  } as MiniAppSummary
}

describe('deriveSetup', () => {
  it('targets next period ceilings, ignores allocation parents', () => {
    const s = deriveSetup(summary())
    const ceilings = s.groups.find((g) => g.id === 'ceilings')
    expect(ceilings?.title).toContain('next period')
    expect(ceilings?.detail).toContain('Food, Groceries, Health, Lifestyle')
    expect(ceilings?.missing).toBe(4)
    expect(s.ceilingPeriodId).toBe(11)
    expect(s.firstMissingCeilingId).toBe(2)
  })

  it('flags only zero/no-movement IDR accounts, never false ones', () => {
    const s = deriveSetup(summary())
    const opening = s.groups.find((g) => g.id === 'opening')
    expect(opening?.detail).toContain('KAS FISIK')
    expect(opening?.detail).not.toContain('Spent To Zero')
    expect(opening?.detail).not.toContain('US Stock')
    expect(opening?.detail).not.toContain('Legacy Payload')
    expect(opening?.missing).toBe(1)
  })

  it('one-time marks do not complete monthly recurring', () => {
    const s = deriveSetup(summary())
    const rec = s.groups.find((g) => g.id === 'recurring')
    expect(rec?.detail).toBe('PLN, XL Satu, Pulsa')
    expect(s.firstMissingRecurringName).toBe('PLN')
    expect(s.complete).toBe(false)
    expect(s.left).toBe(4 + 1 + 3)
  })

  it('complete when ceilings, opening and recurring all set', () => {
    const d = summary()
    d.budgets![1].parents = d.budgets![1].parents.map(
      (p) => ({ ...p, ceiling: 100_000 }))
    d.position.asset_accounts = d.position.asset_accounts.map(
      (a) => ({ ...a, balance_as_of: 1, opening_balance: 1,
        movement_count: 1 }))
    d.recurring!.items = ['PLN', 'XL Satu', 'Pulsa istri', 'Car installment']
      .map((name, i) => ({
        id: i + 1, name, amount: 1, due_day: 1, start_date: null,
        end_date: null, category_id: null, category_name: null,
        occurrences: [], next_due: null }))
    const s = deriveSetup(d)
    expect(s.complete).toBe(true)
    expect(s.groups).toHaveLength(0)
    expect(s.left).toBe(0)
  })

  it('falls back to active period when no planned period exists', () => {
    const d = summary()
    d.budgets = [d.budgets![0]]
    const s = deriveSetup(d)
    expect(s.groups.find((g) => g.id === 'ceilings')?.title)
      .toContain('active period')
    expect(s.ceilingPeriodId).toBe(10)
  })
})
