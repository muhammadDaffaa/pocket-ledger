import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { BudgetHealth, MiniAppSummary, MonthlyFlow } from './api'
import { resetMaskedForTests, setMasked } from './privacy'
import ArchitectureDiagram from './ArchitectureDiagram'
import {
  BudgetAllocationDiagram, HouseholdDiagram, MonthlyFlowDiagram,
} from './screens/insights/Diagrams'
import {
  allocationBuckets, budgetAllocation, householdFlow,
  monthlyFlowFallback, monthlyFlowView,
} from './screens/insights/diagramMath'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); resetMaskedForTests() })

const budget: BudgetHealth = {
  period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
            overall_limit: 3_000_000, is_current: true },
  parents: [
    { id: 1, name: 'Living', tx_type: 'EXPENSE', ceiling: 2_000_000,
      actual: 1_500_000, expense_actual: 1_400_000,
      allocation_actual: 100_000, remaining: 500_000, utilization: 0.75,
      children: [
        { id: 11, name: 'Rent', tx_type: 'ALLOCATION',
          allocated: 500_000, actual: 500_000 },
        { id: 12, name: 'Food', tx_type: 'EXPENSE',
          allocated: 900_000, actual: 900_000 },
      ] },
    { id: 2, name: 'Transport', tx_type: 'EXPENSE', ceiling: 400_000,
      actual: 500_000, expense_actual: 500_000, allocation_actual: 0,
      remaining: -100_000, utilization: 1.25 },
    { id: 3, name: 'Savings', tx_type: 'ALLOCATION', ceiling: 1_000_000,
      actual: 600_000, expense_actual: 0, allocation_actual: 600_000,
      remaining: 400_000, utilization: 0.6 },
  ],
}

const summary = {
  environment: 'test', user: { first_name: 'Alex' },
  position: { available_balance: 4_500_000, tracked_assets: 4_500_000,
    tracked_liabilities: 0, tracked_net_worth: 4_500_000,
    asset_accounts: [], liability_accounts: [] },
  budget, budgets: [budget], budget_config: null, goals: [],
  monthly: [
    { label: 'Nov 2026', income: 3_000_000, expense: 1_000_000,
      surplus: 2_000_000, is_partial: false, available_balance: 2_000_000 },
    { label: 'Dec 2026', income: 5_000_000, expense: 2_000_000,
      surplus: 3_000_000, is_partial: true, available_balance: 4_500_000 },
  ],
  recent: [],
} as MiniAppSummary

const flowPayload: MonthlyFlow = {
  label: 'Dec 2026', period_start: '2026-12-01', as_of: '2026-12-28',
  is_partial: true, opening_available: 2_000_000,
  income: 5_000_000, expense: 2_000_000, surplus: 3_000_000,
  transfers_net: -700_000, transfers_in: 300_000,
  transfers_out: 1_000_000, other_movements: 200_000,
  closing_available: 4_500_000,
}

describe('diagram math', () => {
  it('household: allocation buckets mirror Home, never double-subtracted', () => {
    const buckets = allocationBuckets(budget)
    expect(buckets.map((b) => b.name)).toEqual(['Savings', 'Living / Rent'])
    const flow = householdFlow(summary, budget)
    expect(flow.income).toBe(5_000_000)
    expect(flow.surplus).toBe(3_000_000)
    expect(flow.available).toBe(4_500_000)
    expect(flow.filled).toBe(1_100_000)
    expect(flow.planned).toBe(1_500_000)
    expect(flow.remainingToAllocate).toBe(400_000)
    expect(flow.filledPct).toBeCloseTo(73.33, 1)
    expect(householdFlow(summary, null).buckets).toEqual([])
  })

  it('monthly: transfers separate from surplus, equation reconciles', () => {
    const view = monthlyFlowView(flowPayload)
    expect(view.surplus).toBe(3_000_000) // transfers excluded
    expect(view.reconciles).toBe(true)
    expect(view.result).toBe('surplus')
    const drifted = monthlyFlowView(
      { ...flowPayload, closing_available: 9_999_999 })
    expect(drifted.reconciles).toBe(false)
    const deficit = monthlyFlowView(
      { ...flowPayload, income: 1_000_000, expense: 2_000_000 })
    expect(deficit.result).toBe('deficit')
    expect(deficit.surplus).toBe(-1_000_000)
  })

  it('monthly fallback: snapshots only, transfers MISSING never estimated', () => {
    const view = monthlyFlowFallback(summary)!
    expect(view.opening).toBe(2_000_000)
    expect(view.closing).toBe(4_500_000)
    expect(view.transfersNet).toBeNull()
    expect(view.other).toBeNull()
    expect(view.reconciles).toBe(false)
  })

  it('budget allocation: totals, remaining, over, overall gap', () => {
    const alloc = budgetAllocation(budget)
    expect(alloc.totalBudget).toBe(3_400_000)
    expect(alloc.totalActual).toBe(2_600_000)
    expect(alloc.totalRemaining).toBe(800_000)
    expect(alloc.totalOver).toBe(100_000)
    expect(alloc.overallGap).toBe(-400_000)
    expect(budgetAllocation(null).rows).toEqual([])
  })
})

describe('diagram rendering', () => {
  it('household + budget diagrams render nodes and text versions', () => {
    render(<>
      <HouseholdDiagram data={summary} activeBudget={budget} />
      <BudgetAllocationDiagram activeBudget={budget} />
    </>)
    expect(screen.getByText(/Household financial flow/)).toBeInTheDocument()
    expect(screen.getByText(/Surplus Rp3\.000\.000/)).toBeInTheDocument()
    expect(screen.getAllByText(/Remaining to allocate/).length).toBeGreaterThan(0)
    expect(screen.getByText(/categories exceed it by Rp400\.000/))
      .toBeInTheDocument()
    expect(screen.getAllByText(/Text version/).length).toBe(2)
  })

  it('monthly diagram fetches transfer split and reconciles', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify(flowPayload), { status: 200 })))
    render(<MonthlyFlowDiagram data={summary} initData="x" />)
    expect(await screen.findByText(/Transfers \(separate/))
      .toBeInTheDocument()
    expect(screen.getAllByText(/-Rp700\.000/).length).toBeGreaterThan(0)
    expect(screen.getByText(/= closing ✓/)).toBeInTheDocument()
    expect(screen.getAllByText(/never counted as income or expense/).length)
      .toBeGreaterThan(0)
  })

  it('monthly diagram on old backend: MISSING transfers + retry', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'Not Found' }), { status: 404 })))
    render(<MonthlyFlowDiagram data={summary} initData="x" />)
    expect(await screen.findByText(/Transfer split unavailable/))
      .toBeInTheDocument()
    expect(screen.getAllByText('MISSING').length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: /Retry/ })).toBeInTheDocument()
  })

  it('empty states are honest', async () => {
    const empty = { ...summary,
      position: { ...summary.position, available_balance: 0 },
      monthly: [{ label: 'Dec 2026', income: 0, expense: 0,
                  surplus: 0, is_partial: true, available_balance: 0 }] }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ ...flowPayload, opening_available: 0, income: 0,
        expense: 0, surplus: 0, transfers_net: 0, transfers_in: 0,
        transfers_out: 0, other_movements: 0, closing_available: 0 }),
      { status: 200 })))
    render(<>
      <HouseholdDiagram data={empty} activeBudget={null} />
      <MonthlyFlowDiagram data={empty} initData="x" />
      <BudgetAllocationDiagram activeBudget={null} />
    </>)
    expect(screen.getByText(/No household flow yet/)).toBeInTheDocument()
    expect(await screen.findByText(/No monthly flow yet/))
      .toBeInTheDocument()
    expect(screen.getByText(/No budget allocation yet/)).toBeInTheDocument()
  })

  it('mask hides every diagram amount', () => {
    setMasked(true)
    render(<HouseholdDiagram data={summary} activeBudget={budget} />)
    expect(screen.queryByText(/Rp5\.000\.000/)).toBeNull()
    expect(screen.queryByText(/Rp4\.500\.000/)).toBeNull()
    expect(screen.getAllByText(/Rp••••••/).length).toBeGreaterThan(0)
  })

  it('architecture diagram names real components + auth boundary', () => {
    render(<ArchitectureDiagram />)
    expect(screen.getByText(/How Pocket Ledger works/)).toBeInTheDocument()
    expect(screen.getAllByText(/auth boundary/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/HMAC signature \+ freshness \+ user allowlist/).length)
      .toBeGreaterThan(0)
    expect(screen.getAllByText(/SQLite database/).length).toBeGreaterThan(0)
    expect(screen.getByText(/Text version — architecture/))
      .toBeInTheDocument()
  })
})
