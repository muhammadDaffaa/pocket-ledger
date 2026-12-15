import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
  localStorage.clear()
  delete window.Telegram
})

const summary = {
  environment: 'test',
  user: { first_name: 'Alex' },
  position: {
    available_balance: 1000000, tracked_assets: 1000000,
    tracked_liabilities: 0, tracked_net_worth: 1000000,
    asset_accounts: [], liability_accounts: [],
  },
  budget: {
    period: {
      id: 1, start_date: '2026-11-25', end_date: '2026-12-24',
      overall_limit: 0, is_current: true,
    },
    parents: [
      {
        id: 34, name: 'Financial Allocation', tx_type: 'ALLOCATION',
        ceiling: 2000000, actual: 1500000, expense_actual: 0,
        allocation_actual: 1500000, remaining: 500000,
        utilization: 75, allocated: 0, unallocated: 2000000,
        linked_accounts: [{ id: 3, name: 'Calm Fund', kind: 'ASSET' }],
        children: [],
      },
      {
        id: 17, name: 'Transport', tx_type: 'EXPENSE',
        ceiling: 1300000, actual: 1200000, expense_actual: 200000,
        allocation_actual: 1000000, remaining: 100000,
        utilization: 92, allocated: 1300000, unallocated: 0,
        children: [
          { id: 18, name: 'Gasoline', tx_type: 'EXPENSE',
            allocated: 300000, actual: 200000 },
          { id: 54, name: 'Car Installment', tx_type: 'ALLOCATION',
            allocated: 1000000, actual: 1000000 },
        ],
      },
    ],
  },
  budgets: [],
  budget_periods: [],
  budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
  goals: [],
  monthly: [],
  recent: [],
}

describe('allocation categories', () => {
  it('shows home allocation progress and budget split', async () => {
    window.Telegram = {
      WebApp: {
        colorScheme: 'dark', themeParams: {}, initData: 'signed-test',
        ready: () => {}, expand: () => {},
      },
    }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify(summary),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )))
    render(<ToastProvider><App /></ToastProvider>)

    // Home saving/allocation progress card.
    expect(await screen.findByText(/Allocation Progress/)).toBeInTheDocument()
    expect(screen.getByText(/Financial Allocation/)).toBeInTheDocument()
    expect(screen.getByText(/Transport \/ Car Installment/)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /Budget/ }))
    expect(await screen.findByText(/Actual spent/)).toBeInTheDocument()
    expect(screen.getByText(/Allocation filled/)).toBeInTheDocument()
    // Expense actual excludes allocation: Rp200.000, filled Rp2.500.000.
    expect(screen.getByText('Rp200.000')).toBeInTheDocument()
    expect(screen.getByText('Rp2.500.000')).toBeInTheDocument()
  })
})
