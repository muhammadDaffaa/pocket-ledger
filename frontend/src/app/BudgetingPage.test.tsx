import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { BudgetingPage } from './BudgetingPage'

describe('BudgetingPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/budgets/current')) {
        return new Response(JSON.stringify({
          period: { id: 1, start_date: '2026-12-01', end_date: '2026-12-31', overall_limit: 1000000, category_limits: [] },
          parents: [{ id: 1, name: 'Groceries', ceiling: 500000, allocated: 400000, unallocated: 100000, actual: 300000, remaining: 200000, width_percent: 60, health_status: 'HEALTHY', allocation_status: 'FULLY_ALLOCATED' }],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/savings-goals')) {
        return new Response(JSON.stringify([
          { id: 1, name: 'Emergency', active: true, account_id: 3, account_name: 'Savings', target_amount: 5000000, target_date: '2027-06-30', current_saved: 4000000, remaining_to_target: 1000000, progress_percent: 80, planned_this_cycle: 0, actual_this_cycle: 0, remaining_this_cycle: 0, remaining_cycles: null, suggested_amount_per_cycle: null, estimated_completion: null, projection_advisory: true },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
  })

  it('renders backend Budget and Savings overview', async () => {
    render(<BudgetingPage />)
    expect(await screen.findByRole('heading', { name: 'Budgeting' })).toBeInTheDocument()
    expect(screen.getByText('Groceries')).toBeInTheDocument()
    expect(screen.getByText('Emergency')).toBeInTheDocument()
  })
})
