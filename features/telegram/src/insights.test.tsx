import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { BudgetHealth, CashflowBucket, MiniAppSummary } from './api'
import Insights from './screens/Insights'
import {
  budgetUtilization, compactIdr, expenseBreakdown, fullMonthsWithData,
  linePath, momInsight, savingsProgress, scalePoints, yDomain, zeroY,
} from './screens/insights/chartMath'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const bucket = (label: string, income: number, expense: number,
  is_partial = false): CashflowBucket => ({
  label, income, expense, net: income - expense, is_partial,
})

const budget: BudgetHealth = {
  period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
            overall_limit: 0, is_current: true },
  parents: [
    { id: 1, name: 'Living', tx_type: 'EXPENSE', ceiling: 2_000_000,
      actual: 1_500_000, expense_actual: 1_500_000, allocation_actual: 0,
      remaining: 500_000, utilization: 0.75 },
    { id: 2, name: 'Transport', tx_type: 'EXPENSE', ceiling: 400_000,
      actual: 500_000, expense_actual: 500_000, allocation_actual: 0,
      remaining: -100_000, utilization: 1.25 },
    { id: 3, name: 'Savings', tx_type: 'ALLOCATION', ceiling: 1_000_000,
      actual: 1_000_000, expense_actual: 0, allocation_actual: 1_000_000,
      remaining: 0, utilization: 1 },
  ],
}

describe('chart math', () => {
  it('domain includes zero and handles flat/empty', () => {
    expect(yDomain([[]])).toEqual({ min: 0, max: 1 })
    const d = yDomain([[100, -50], [0]])
    expect(d.min).toBeLessThan(-50)
    expect(d.max).toBeGreaterThan(100)
    expect(zeroY(100, { min: -100, max: 100 })).toBe(50)
  })

  it('scale + path are monotonic in x and bounded', () => {
    const pts = scalePoints([0, 50, 100], 340, 100, { min: 0, max: 100 })
    expect(pts[0].y).toBe(100)
    expect(pts[2].y).toBe(0)
    expect(pts[1].x).toBeGreaterThan(pts[0].x)
    expect(linePath(pts)).toMatch(/^M[\d.]+,[\d.]+ L/)
    expect(scalePoints([5], 340, 100, { min: 0, max: 10 })[0].x).toBe(170)
  })

  it('compact axis money', () => {
    expect(compactIdr(1_500_000)).toBe('Rp1,5jt')
    expect(compactIdr(250_000)).toBe('Rp250rb')
    expect(compactIdr(-900)).toBe('-Rp900')
    expect(compactIdr(2_000_000_000)).toBe('Rp2M')
  })

  it('expense breakdown excludes allocation, shares sum to 100', () => {
    const { rows, total } = expenseBreakdown(budget)
    expect(total).toBe(2_000_000)
    expect(rows.map((r) => r.name)).toEqual(['Living', 'Transport'])
    expect(rows[0].sharePct).toBe(75)
    expect(rows[0].budgetPct).toBe(75)
    expect(rows[1].budgetPct).toBe(125)
    expect(expenseBreakdown(null)).toEqual({ rows: [], total: 0 })
  })

  it('budget utilization remaining/over', () => {
    const rows = budgetUtilization(budget)
    const transport = rows.find((r) => r.name === 'Transport')!
    expect(transport.remaining).toBe(-100_000)
    expect(transport.over).toBe(100_000)
    expect(transport.usedPct).toBe(125)
    expect(rows[0].name).toBe('Transport') // highest used first
  })

  it('savings progress remaining and no-target honesty', () => {
    const rows = savingsProgress([
      { id: 1, name: 'Education', target_amount: 10_000_000,
        current_saved: 2_500_000 },
      { id: 2, name: 'Open', current_saved: 100 },
    ] as MiniAppSummary['goals'])
    expect(rows[0]).toMatchObject({ remaining: 7_500_000, progressPct: 25 })
    expect(rows[1].progressPct).toBeNull()
  })
})

describe('insight gating', () => {
  it('insufficient under 3 full months; zeros and partial never count', () => {
    const buckets = [
      bucket('Jul 2026', 0, 0), bucket('Aug 2026', 0, 0),
      bucket('Sep 2026', 0, 0), bucket('Oct 2026', 0, 0),
      bucket('Nov 2026', 3_000_000, 1_000_000),
      bucket('Dec 2026', 5_000_000, 2_000_000, true),
    ]
    expect(fullMonthsWithData(buckets)).toBe(1)
    expect(momInsight(buckets)).toEqual(
      { kind: 'insufficient', fullMonths: 1 })
  })

  it('ready at 3 full months, compares last two full only', () => {
    const buckets = [
      bucket('Sep 2026', 4_000_000, 2_000_000),
      bucket('Oct 2026', 5_000_000, 2_000_000),
      bucket('Nov 2026', 6_000_000, 3_000_000),
      bucket('Dec 2026', 99_000_000, 1, true),
    ]
    const insight = momInsight(buckets)
    expect(insight.kind).toBe('ready')
    if (insight.kind === 'ready') {
      expect(insight.label).toBe('Nov 2026')
      expect(insight.incomePct).toBe(20)
      expect(insight.expensePct).toBe(50)
      expect(insight.netPct).toBe(0)
    }
  })

  it('zero previous month yields null pct, never Infinity', () => {
    const buckets = [
      bucket('Sep 2026', 0, 1_000), bucket('Oct 2026', 0, 1_000),
      bucket('Nov 2026', 5_000, 1_000),
    ]
    const insight = momInsight(buckets)
    if (insight.kind === 'ready') expect(insight.incomePct).toBeNull()
    else throw new Error('expected ready')
  })
})

function summary(): MiniAppSummary {
  return {
    environment: 'test', user: { first_name: 'Alex' },
    position: { available_balance: 0, tracked_assets: 0,
      tracked_liabilities: 0, tracked_net_worth: 0,
      asset_accounts: [], liability_accounts: [] },
    budget, budgets: [budget], budget_config: null,
    goals: [{ id: 1, name: 'Education', target_amount: 10_000_000,
              current_saved: 2_500_000, progress_percent: 25 }],
    monthly: [
      { label: 'Nov 2026', income: 3_000_000, expense: 1_000_000,
        surplus: 2_000_000, is_partial: false },
      { label: 'Dec 2026', income: 5_000_000, expense: 2_000_000,
        surplus: 3_000_000, is_partial: true },
    ],
    recent: [],
  } as MiniAppSummary
}

describe('Insights page', () => {
  it('renders all five charts, gated insight, tables, tap tooltip', () => {
    render(<Insights data={summary()} initData="x"
      activeBudget={budget} onBack={() => {}} />)
    expect(screen.getByRole('img', { name: /Cash flow trend, 6m/ }))
      .toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Monthly trend/ }))
      .toBeInTheDocument()
    expect(screen.getByText(/needs 3 full months/)).toBeInTheDocument()
    expect(screen.getByText(/75% of expense/)).toBeInTheDocument()
    expect(screen.getAllByText(/over by Rp100\.000/).length).toBeGreaterThan(0)
    expect(screen.getByText(/No savings history chart/)).toBeInTheDocument()
    expect(screen.getAllByText(/Data table/).length).toBe(5)
    // Tap the Dec bucket rect (title carries values) -> tooltip text.
    const titles = document.querySelectorAll('title')
    const dec = [...titles].find((t) => t.textContent?.startsWith('Dec 2026:'))
    fireEvent.click(dec!.parentElement!)
    expect(screen.getByText(/Dec 2026 \(so far\)/)).toBeInTheDocument()
  })

  it('period switch fetches daily buckets; error state is honest', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'Not Found' }), { status: 404 })))
    render(<Insights data={summary()} initData="x"
      activeBudget={budget} onBack={() => {}} />)
    fireEvent.click(screen.getByRole('tab', { name: '7D' }))
    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((a) => a.textContent?.includes('Not Found'))).toBe(true)
    expect(screen.getAllByRole('button', { name: /Retry/ }).length)
      .toBeGreaterThan(0)
    expect(screen.getByRole('tab', { name: '7D' }))
      .toHaveAttribute('aria-selected', 'true')
  })

  it('empty states when no data anywhere', () => {
    const empty = summary()
    empty.monthly = [{ label: 'Dec 2026', income: 0, expense: 0,
                       surplus: 0, is_partial: true }]
    empty.goals = []
    render(<Insights data={empty} initData="x"
      activeBudget={null} onBack={() => {}} />)
    expect(screen.getByText(/No cash flow in this period/)).toBeInTheDocument()
    expect(screen.getByText(/No budget categories/)).toBeInTheDocument()
    expect(screen.getByText(/No savings goals/)).toBeInTheDocument()
  })
})
