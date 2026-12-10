import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { DashboardPage } from './DashboardPage'

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/budgets/current')) {
        return new Response(JSON.stringify({
          period: { id: 1, start_date: '2026-12-01', end_date: '2026-12-31', overall_limit: 0, category_limits: [] },
          parents: [],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/financial-position')) {
        return new Response(JSON.stringify({ as_of: '2026-12-05', available_balance: 1000, tracked_assets: 2000, tracked_liabilities: 500, tracked_net_worth: 1500 }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/cash-flow')) {
        return new Response(JSON.stringify({ buckets: [{ income: 1000, expense: 400, surplus: 600 }] }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/funding')) {
        return new Response(JSON.stringify({ total_expense: 400, credit_funded_amount: 100, credit_funded_percent: 25 }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/expense-classification')) {
        return new Response(JSON.stringify({ essential_expense: 100, lifestyle_expense: 200, unclassified_expense: 100 }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/emergency-fund')) {
        return new Response(JSON.stringify({}), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/savings-goals')) {
        return new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
  })

  it('renders period-aware Dashboard KPIs', async () => {
    render(<DashboardPage />)
    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument()
    expect(screen.getByText('Tracked Net Worth')).toBeInTheDocument()
    expect(screen.getByText('Expense classification')).toBeInTheDocument()
  })

  it('shows controlled 500 state and recovers with Retry', async () => {
    let budgetAttempts = 0
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/budgets/current')) {
        budgetAttempts += 1
        if (budgetAttempts === 1) {
          return new Response(JSON.stringify({ detail: 'synthetic dashboard failure' }), {
            status: 500,
            headers: { 'Content-Type': 'application/json' },
          })
        }
        return new Response(JSON.stringify({
          period: { id: 1, start_date: '2026-12-01', end_date: '2026-12-31', overall_limit: 0, category_limits: [] },
          parents: [],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/financial-position')) {
        return new Response(JSON.stringify({
          as_of: '2026-12-05',
          available_balance: 1000,
          tracked_assets: 2000,
          tracked_liabilities: 500,
          tracked_net_worth: 1500,
          asset_accounts: [],
          liability_accounts: [],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/cash-flow')) {
        return new Response(JSON.stringify({ buckets: [{ income: 1000, expense: 400, surplus: 600 }] }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/funding')) {
        return new Response(JSON.stringify({ total_expense: 400, credit_funded_amount: 100, credit_funded_percent: 25 }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/expense-classification')) {
        return new Response(JSON.stringify({ essential_expense: 100, lifestyle_expense: 200, unclassified_expense: 100 }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/emergency-fund') || url.includes('/savings-goals')) {
        return new Response(url.includes('/savings-goals') ? '[]' : '{}', { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))

    render(<DashboardPage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeInTheDocument())
    const period = screen.getByRole('combobox', { name: 'Period' })
    await userEvent.selectOptions(period, 'custom')
    expect(period).toHaveValue('custom')

    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
    expect(screen.queryByText(/traceback|<html/i)).not.toBeInTheDocument()

    const retry = screen.getByRole('button', { name: 'Retry' })
    expect(retry).toBeEnabled()
    await userEvent.click(retry)
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()

    await waitFor(() => expect(budgetAttempts).toBe(2))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
    expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeInTheDocument()
    expect(period).toHaveValue('custom')
  })
})
