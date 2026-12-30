import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import InsightV2 from './insight-v2'
import UtilizationV2 from './utilization-v2'
import type {
  AccountTrend, BudgetHealth, MiniAppSummary, PeriodComparison,
} from '../api'

afterEach(cleanup)

const comparison = {
  as_of: '2026-12-29', has_current: true, has_previous: true,
  periods: [
    { budget_period_id: 1, label: '25 Nov 2026 – 24 Dec 2026',
      short_label: '25 Nov', period_start: '2026-11-25',
      period_end: '2026-12-24', is_current: false, is_partial: false,
      income: 10000000, expense: 7000000, net: 3000000 },
    { budget_period_id: 2, label: '25 Dec 2026 – 24 Jan 2027',
      short_label: '25 Dec', period_start: '2026-12-25',
      period_end: '2027-01-24', is_current: true, is_partial: true,
      income: 10000000, expense: 1800000, net: 8200000 },
  ],
  comparison: {
    day_n: 5, current_period_id: 2, current_start: '2026-12-25',
    current_end: '2027-01-24', current_expense: 1800000,
    previous_period_id: 1, previous_start: '2026-11-25',
    previous_window_end: '2026-11-29', previous_expense: 1500000,
    delta: 300000, delta_pct: 20,
    categories: [
      { category_id: 11, name: 'Living TEST', current: 1600000,
        previous: 1000000, delta: 600000, direction: 'up' },
      { category_id: 12, name: 'Food TEST', current: 200000,
        previous: 500000, delta: -300000, direction: 'down' },
    ],
  },
} as unknown as PeriodComparison

const trend = {
  buckets: [
    { key: 'a', label: '25 Nov 2026 – 24 Dec 2026', short_label: '25 Nov',
      is_partial: false, available: 1000000, total_assets: 3000000,
      debt: 2000000 },
    { key: 'b', label: '25 Dec 2026 – 24 Jan 2027', short_label: '25 Dec',
      is_partial: true, available: -500000, total_assets: 2500000,
      debt: 1800000 },
  ],
} as unknown as AccountTrend

describe('insight v2', () => {
  it('in/out bars tap detail, day-N delta, category up/down, trend', () => {
    render(<InsightV2 initData="x" comparison={comparison} trend={trend} />)
    expect(screen.getByText(/Day 5: out/)).toBeInTheDocument()
    expect(screen.getByText(/Spending more by/)).toBeInTheDocument()
    expect(screen.getByText(/up Rp600\.000/)).toBeInTheDocument()
    expect(screen.getByText(/down Rp300\.000/)).toBeInTheDocument()
    expect(screen.getByText(/transfers excluded/)).toBeInTheDocument()
    // Tap previous period bar -> detail switches.
    fireEvent.click(screen.getByRole('button',
      { name: /25 Nov 2026/ }))
    expect(screen.getByText(/Net/)).toBeInTheDocument()
    // Trend period chips + minus balance labelled.
    fireEvent.click(screen.getByRole('button', { name: '25 Nov' }))
    expect(screen.getAllByText(/Balance/).length).toBeGreaterThan(0)
    expect(screen.queryByText(/est\./i)).toBeNull()
    // Insight cards collapse/open like Home cards.
    const head = screen.getByRole('button', { name: /In vs out per period/ })
    expect(head).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(head)
    expect(head).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(/Tap a period for detail/)).toBeNull()
    fireEvent.click(head)
    expect(screen.getByText(/Tap a period for detail/)).toBeInTheDocument()
  })

  it('empty comparison is honest', () => {
    const empty = { ...comparison, periods: [], comparison: null,
      has_current: false, has_previous: false } as PeriodComparison
    render(<InsightV2 initData="x" comparison={empty} trend={null} />)
    expect(screen.getAllByText('Not enough data yet').length)
      .toBeGreaterThanOrEqual(2)
  })
})

const summary = {
  position: {
    available_balance: 4000000, tracked_assets: 6000000,
    tracked_liabilities: 1500000, tracked_net_worth: 4500000,
    asset_accounts: [
      { account_id: 1, name: 'Bank TEST', subtype: 'SAVINGS',
        balance_as_of: 4000000, currency: 'IDR', active: true },
      { account_id: 2, name: 'Reserved TEST', subtype: 'SAVINGS',
        balance_as_of: 2000000, currency: 'IDR', reserved: true,
        active: true },
      { account_id: 3, name: 'USD TEST', subtype: 'BROKERAGE',
        balance_as_of: 12345, currency: 'USD', active: true },
    ],
    liability_accounts: [],
  },
  debt_health: { debt_items: [
    { account_id: 9, name: 'CC TEST', subtype: 'CREDIT_CARD', owed: 1500000,
      credit_limit: 5000000, utilization_pct: 30, available_limit: 3500000,
      recorded_principal: null, paid_recorded: null, remaining_pct: null,
      installment: null },
    { account_id: 10, name: 'Car TEST', subtype: 'LOAN', owed: 9000000,
      credit_limit: null, utilization_pct: null, available_limit: null,
      recorded_principal: 12000000, paid_recorded: 3000000,
      remaining_pct: 75,
      installment: { amount: 1000000, due_day: 5, remaining_count: 9,
        window_total: null, next_due: '2027-01-05' } },
  ] },
  goals: [{ id: 1, name: 'Education TEST', target_amount: 10000000,
    current_saved: 2500000, progress_percent: 25, target_date: '2028-01-01' }],
} as unknown as MiniAppSummary

const budget = {
  period: { id: 2, start_date: '2026-12-25', end_date: '2027-01-24',
    overall_limit: 0, is_current: true },
  parents: [
    { id: 11, name: 'Living TEST', ceiling: 1000000, actual: 1200000,
      remaining: -200000, utilization: 120 },
    { id: 12, name: 'Food TEST', ceiling: 0, actual: 300000,
      remaining: 0, utilization: null },
  ],
} as unknown as BudgetHealth

describe('utilization v2', () => {
  it('budget over, card limit, payoff, savings, locked vs usable, USD separate', () => {
    render(<UtilizationV2 data={summary} budget={budget} />)
    expect(screen.getByText(/Over by Rp200\.000/)).toBeInTheDocument()
    expect(screen.getByText('ceiling not set')).toBeInTheDocument()
    expect(screen.getByText(/30% used/)).toBeInTheDocument()
    expect(screen.getByText(/25% paid/)).toBeInTheDocument()
    expect(screen.getByText(/25% saved/)).toBeInTheDocument()
    expect(screen.getByText(/Usable now/)).toBeInTheDocument()
    expect(screen.getByText(/Reserved TEST/)).toBeInTheDocument()
    expect(screen.getByText(/USD, separate, not converted/))
      .toBeInTheDocument()
    expect(screen.getByText(/\$123\.45/)).toBeInTheDocument()
  })

  it('empty states honest', () => {
    const empty = { ...summary, goals: [], debt_health: null,
      position: { ...summary.position, asset_accounts: [] } }
    render(<UtilizationV2 data={empty as MiniAppSummary} budget={null} />)
    expect(screen.getByText('No budget yet')).toBeInTheDocument()
    expect(screen.getByText('No credit card')).toBeInTheDocument()
    expect(screen.getByText('No debt tracked')).toBeInTheDocument()
    expect(screen.getByText('No savings target yet')).toBeInTheDocument()
  })
})
