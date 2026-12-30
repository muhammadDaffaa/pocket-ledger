import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ExpenseByCategory, MiniAppSummary, PeriodComparison } from '../api'
import InsightV3, { splitBudget } from './insight-v3'

// Dummy TEST figures only — never mockup/production numbers.
function summary(): MiniAppSummary {
  return {
    environment: 'test', user: { first_name: 'TEST' },
    position: {
      available_balance: 1_000_000, tracked_assets: 3_000_000,
      tracked_liabilities: 5_000_000, tracked_net_worth: -2_000_000,
      asset_accounts: [],
      liability_accounts: [],
    },
    budget: {
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 0, is_current: true },
      parents: [
        { id: 11, name: 'Transport TEST', tx_type: 'EXPENSE',
          ceiling: 400_000, actual: 516_000, remaining: -116_000,
          utilization: 129 },
        { id: 12, name: 'Core TEST', tx_type: 'EXPENSE',
          ceiling: 1_000_000, actual: 310_000, remaining: 690_000,
          utilization: 31 },
        { id: 13, name: 'Lifestyle TEST', tx_type: 'EXPENSE',
          ceiling: 0, actual: 900_000, remaining: 0, utilization: null },
        { id: 14, name: 'Alloc TEST', tx_type: 'ALLOCATION',
          ceiling: 2_000_000, actual: 1_000_000, remaining: 1_000_000,
          utilization: 50 },
      ],
    },
    budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
    goals: [{ id: 1, name: 'Education TEST', target_amount: 100_000_000,
      current_saved: 800_000 }],
    monthly: [],
    debt_health: {
      cc_owed: 0, other_debt: 5_000_000, total_debt: 5_000_000,
      debt_items: [{
        account_id: 9, name: 'Instalment TEST', subtype: 'INSTALLMENT',
        owed: 5_000_000, share_pct: 100, credit_limit: null,
        utilization_pct: null, available_limit: null,
        recorded_principal: 6_000_000, paid_recorded: 1_000_000,
        remaining_pct: 83,
        installment: { amount: 200_000, due_day: 5, remaining_count: 25,
          total_count: 48, paid_count: 13, window_total: 9_600_000,
          next_due: '2027-02-05' },
      }],
      wife_reimburse_owed: 0, wife_reimburse_claim_count: 0,
      monthly_income: 10_000_000, income_period: 'cycle',
      income_is_current_cycle: true, fixed_debt_service: 200_000,
      cc_debt_service: 0, cc_service_basis: 'test',
      monthly_debt_service: 200_000, debt_service_ratio_pct: 25,
      dsr_status: null, total_debt_income_multiple: null,
      multiple_status: null,
    },
    recent: [],
  }
}

const comparison: PeriodComparison = {
  as_of: '2026-12-30', has_current: true, has_previous: false,
  periods: [{ budget_period_id: 1, label: 'Cycle TEST',
    short_label: 'Dec', period_start: '2026-12-25',
    period_end: '2027-01-24', is_current: true, is_partial: true,
    income: 10_000_000, expense: 4_500_000, net: 5_500_000,
    expense_paid: 4_000_000, debt_repayment: 1_500_000,
    cash_outflow: 5_500_000,
    repayments: [{ account_id: 9, name: 'Hutang TEST',
      amount: 1_500_000, count: 1, sources: ['Saving TEST'] }] }],
  comparison: { day_n: 6, current_period_id: 1,
    current_start: '2026-12-25', current_end: '2027-01-24',
    current_expense: 4_500_000, previous_period_id: null,
    previous_start: null, previous_window_end: null,
    previous_expense: null, delta: null, delta_pct: null,
    categories: [] },
}

const categories: ExpenseByCategory = {
  as_of: '2026-12-30', mode: 'cycle', months: 0, cycles: 1,
  total: 1_726_000, bucket_count: 1, active_buckets: 1,
  avg_per_active_bucket: 1_726_000, categories: [],
  buckets: [{ key: 'c1', month: '2026-12', label: 'Cycle TEST',
    short_label: 'Dec', period_start: '2026-12-25',
    period_end: '2027-01-24', budget_period_id: 1, is_partial: true,
    total: 1_726_000,
    segments: [
      { category_id: 13, name: 'Lifestyle TEST', amount: 900_000 },
      { category_id: 11, name: 'Transport TEST', amount: 516_000 },
      { category_id: 12, name: 'Core TEST', amount: 310_000 },
    ] }],
}

afterEach(cleanup)

describe('InsightV3', () => {
  it('splitBudget: budgeted kept separate from unbudgeted (not 142%)', () => {
    const s = splitBudget(summary())
    expect(s.berActual).toBe(826_000)
    expect(s.berCeiling).toBe(1_400_000)
    expect(s.belumActual).toBe(900_000)
  })

  it('Analytics: money in/out, savings rate, donut, categories', () => {
    const { container } = render(
      <InsightV3 data={summary()} initData="t" mode="analytics"
        comparison={comparison} categories={categories}
        onAturBudget={vi.fn()} />)
    expect(screen.getByRole('heading', { name: 'Analytics' })).toBeInTheDocument()
    expect(screen.getByText('Cash Outflow')).toBeInTheDocument()
    expect(screen.getByText('Debt repayment')).toBeInTheDocument()
    expect(screen.getByText(/Not expense, not budget/))
      .toBeInTheDocument()
    expect(screen.getByText('Hutang TEST')).toBeInTheDocument()
    expect(screen.getByText(/Saving TEST/)).toBeInTheDocument()
    expect(screen.getByText('Savings Rate')).toBeInTheDocument()
    expect(screen.getByText('Expense Breakdown')).toBeInTheDocument()
    expect(screen.getAllByText(/Income/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/Expense/).length).toBeGreaterThan(0)
    expect(screen.getByText(/Vs last cycle: not enough data yet/))
      .toBeInTheDocument()
    expect(screen.getAllByText('Lifestyle TEST').length).toBeGreaterThan(0)
    expect(container.querySelectorAll('.v3-card').length)
      .toBeGreaterThanOrEqual(3)
  })

  it('Savings: balance shows even when cycle income is Rp0', () => {
    const data = summary()
    data.position.asset_accounts = [
      { account_id: 21, name: 'Calm TEST', subtype: 'SAVINGS',
        balance_as_of: 500_000, currency: 'IDR', reserved: true,
        active: true },
      { account_id: 22, name: 'Rent TEST', subtype: 'BANK',
        balance_as_of: 1_500_000, currency: 'IDR', reserved: true,
        active: true },
    ]
    const comp: PeriodComparison = { ...comparison, periods: [
      { budget_period_id: 0, label: 'Prev TEST', short_label: 'Nov',
        period_start: '2026-11-25', period_end: '2026-12-24',
        is_current: false, is_partial: false,
        income: 10_000_000, expense: 6_000_000, net: 4_000_000 },
      { ...comparison.periods[0], income: 0, expense: 2_100_000,
        net: -2_100_000 },
    ] }
    render(<InsightV3 data={data} initData="t" mode="analytics"
      comparison={comp} categories={categories} onAturBudget={vi.fn()} />)
    expect(screen.getByText('Rp2M')).toBeInTheDocument()
    expect(screen.getByText('Calm TEST')).toBeInTheDocument()
    expect(screen.getByText(/No income recorded this cycle yet/))
      .toBeInTheDocument()
    expect(screen.getAllByText("40%").length).toBeGreaterThan(0)
  })

  it('Budget: hero is budgeted only, unbudgeted separate, over flagged', () => {
    render(<InsightV3 data={summary()} initData="t"
      comparison={comparison} categories={categories}
      onAturBudget={vi.fn()} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Budget' }))
    expect(screen.getByText('Rp826.000')).toBeInTheDocument()
    expect(screen.getByText(/Budgeted Rp1\.400\.000 \(59%\)/))
      .toBeInTheDocument()
    expect(screen.getByText(/129% · Rp116k over/)).toBeInTheDocument()
    expect(screen.getByText(/No budget yet · Rp900\.000/))
      .toBeInTheDocument()
  })

  it('Debt & goals: net worth, instalments, DSR, goals', () => {
    render(<InsightV3 data={summary()} initData="t"
      comparison={comparison} categories={categories}
      onAturBudget={vi.fn()} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Debt & goals' }))
    expect(screen.getByText('Net worth')).toBeInTheDocument()
    expect(screen.getByText(/13 of 48 instalments/)).toBeInTheDocument()
    expect(screen.getByText('Debt payments as share of income'))
      .toBeInTheDocument()
    expect(screen.getByText('Education TEST')).toBeInTheDocument()
    expect(screen.getByText('Allocation this cycle')).toBeInTheDocument()
  })
})
