import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
  delete window.Telegram
})

const futureOnlySummary = {
  environment: 'test',
  user: { first_name: 'Alex' },
  position: {
    available_balance: 0, tracked_assets: 0, tracked_liabilities: 0,
    tracked_net_worth: 0, asset_accounts: [], liability_accounts: [],
  },
  budget: null,
  budgets: [{
    period: {
      id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
      overall_limit: 6000000, is_current: false,
    },
    parents: [
      {
        id: 10, name: 'Food', ceiling: 500000, actual: 125000,
        remaining: 375000, utilization: 25, allocated: 200000,
        unallocated: 300000,
        children: [{ id: 11, name: 'Groceries', allocated: 200000, actual: 125000 }],
      },
      {
        id: 12, name: 'Baby Needs', ceiling: 0, actual: 0,
        remaining: 0, utilization: null, allocated: 0, unallocated: 0,
        children: [],
      },
    ],
  }],
  budget_periods: [{
    id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
    overall_limit: 6000000, is_current: false, tx_count: 0,
  }],
  budget_planning: {
    has_active: false, future_count: 1, max_future: 3,
    can_create_next: true,
    next_start_date: '2027-01-25', next_end_date: '2027-02-24',
    active_start_date: '2026-11-25', active_end_date: '2026-12-24',
  },
  budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
  goals: [],
  monthly: [],
  recent: [],
}

describe('budget tab from a future-only state', () => {
  it('shows budget vs actual, create buttons, collapsed categories, one save', async () => {
    window.Telegram = {
      WebApp: {
        colorScheme: 'dark', themeParams: {}, initData: 'signed-test',
        ready: () => {}, expand: () => {},
      },
    }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify(futureOnlySummary),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )))
    render(<ToastProvider><App /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Budget/ }))

    // Budget vs actual summary is always visible.
    expect(await screen.findByText(/Overall limit/)).toBeInTheDocument()
    expect(screen.getByText(/Total category ceilings \(1\/2 filled\)/)).toBeInTheDocument()
    expect(screen.getByText(/Actual spent/)).toBeInTheDocument()
    expect(screen.getByText(/Remaining of overall limit/)).toBeInTheDocument()
    expect(screen.getAllByText(/planning ahead/i).length).toBeGreaterThan(0)

    // Both unblock buttons are at the top with exact dates + count.
    expect(screen.getByRole('button', { name: /Create active period 25 Nov 2026/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create next payday cycle 25 Jan 2027.*planning 1\/3/ })).toBeInTheDocument()

    // Category list is collapsed by default with a one-line summary.
    expect(screen.queryByText(/Groceries/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Categories · 1\/2 ceilings/ }))
    expect(await screen.findByText(/Rp375\.000 left · 25% used/)).toBeInTheDocument()

    // Expanding a category shows exactly one atomic save button.
    fireEvent.click(screen.getByRole('button', { name: /▸ Food/ }))
    expect(await screen.findByRole('button', { name: /Save Ceiling \+ Allocations/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^💾 Save Ceiling$/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Save Subcategory Allocations/ })).not.toBeInTheDocument()
  })
})
