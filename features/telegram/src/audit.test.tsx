import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import AddForm from './AddForm'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
  delete window.Telegram
})

const summary = {
  environment: 'test', user: { first_name: 'Alex' },
  position: {
    available_balance: 100000, tracked_assets: 100000,
    tracked_liabilities: 50000, tracked_net_worth: 50000,
    asset_accounts: [{ account_id: 1, name: 'BCA', subtype: 'SAVINGS', balance_as_of: 100000, currency: 'IDR' }],
    liability_accounts: [{ account_id: 2, name: 'CC TEST', subtype: 'CREDIT_CARD', balance_as_of: 50000, currency: 'IDR' }],
  },
  budget: null, budgets: [], budget_periods: [], goals: [], monthly: [], recent: [],
}

function stubTelegram() {
  window.Telegram = { WebApp: {
    colorScheme: 'light', themeParams: {}, initData: 'signed-test',
    ready: () => {}, expand: () => {},
  } }
}

describe('all-tabs audit fixes', () => {
  it('error state offers Retry and recovers', async () => {
    stubTelegram()
    let calls = 0
    vi.stubGlobal('fetch', vi.fn(async () => {
      calls += 1
      return calls === 1
        ? new Response(JSON.stringify({ detail: 'boom' }), { status: 500, headers: { 'Content-Type': 'application/json' } })
        : new Response(JSON.stringify(summary), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    render(<ToastProvider><App /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Retry/ }))
    expect(await screen.findByText(/Available balance/)).toBeInTheDocument()
  })

  it('Home Quiet Wealth has compact Accounts, no Liabilities card; recent empty state shows', async () => {
    stubTelegram()
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      String(url).includes('/form-data')
        ? new Response(JSON.stringify({ environment: 'test', categories: [], budget_period_id: null, budget_periods: [], writes_enabled: true }),
            { status: 200, headers: { 'Content-Type': 'application/json' } })
        : String(url).includes('/transactions/history')
          ? new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, pages: 1, daily_subtotals: [] }),
              { status: 200, headers: { 'Content-Type': 'application/json' } })
          : new Response(JSON.stringify(summary), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider><App /></ToastProvider>)
    await screen.findByText(/Available balance/)
    // Quiet Wealth Home: compact Accounts + gear full list.
    expect(screen.getByText('Accounts')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Accounts and settings' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Liabilities/ })).toBeNull()
    expect(screen.queryByText(/Monthly|Allocation|Savings Goals/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Transactions/ }))
    expect(await screen.findByText(/No transactions yet/)).toBeInTheDocument()
  })

  it('add form load error offers Retry', async () => {
    let calls = 0
    vi.stubGlobal('fetch', vi.fn(async () => {
      calls += 1
      return calls === 1
        ? new Response(JSON.stringify({ detail: 'down' }), { status: 500, headers: { 'Content-Type': 'application/json' } })
        : new Response(JSON.stringify({ environment: 'test', categories: [], budget_period_id: null, budget_periods: [], writes_enabled: false }),
            { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    render(<ToastProvider><AddForm initData="x" accounts={[]} liabilities={[]}
      balance={0} netWorth={0} budgetParents={[]} onDone={() => {}} /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Try again/ }))
    expect(await screen.findByText(/Writes are disabled/)).toBeInTheDocument()
  })
})
