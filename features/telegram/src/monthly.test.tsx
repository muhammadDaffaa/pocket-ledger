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

function summary(monthly: unknown[]) {
  return {
    environment: 'test',
    user: { first_name: 'Alex' },
    position: {
      available_balance: 0, tracked_assets: 0, tracked_liabilities: 0,
      tracked_net_worth: 0, asset_accounts: [], liability_accounts: [],
    },
    budget: null, budgets: [], budget_periods: [],
    budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
    goals: [], monthly, recent: [],
  }
}

function renderApp(monthly: unknown[]) {
  window.Telegram = {
    WebApp: {
      colorScheme: 'dark', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    },
  }
  vi.stubGlobal('fetch', vi.fn(async () => new Response(
    JSON.stringify(summary(monthly)),
    { status: 200, headers: { 'Content-Type': 'application/json' } },
  )))
  render(<ToastProvider><App /></ToastProvider>)
}

const months = [
  { label: 'Nov 2026', income: 3000000, expense: 1000000, surplus: 2000000,
    tracked_assets: 14900000, tracked_liabilities: 6400000,
    tracked_net_worth: 8500000, debt_to_asset_ratio: 0.4295,
    net_worth_change: 8500000, is_partial: false },
  { label: 'Dec 2026', income: 0, expense: 0, surplus: 0,
    tracked_assets: 16500000, tracked_liabilities: 8000000,
    tracked_net_worth: 8500000, debt_to_asset_ratio: 0.4848,
    net_worth_change: 0, is_partial: true },
]

describe('monthly card removed from Beranda v3', () => {
  it('no Monthly/surplus card; hero only', async () => {
    renderApp(months)
    expect(await screen.findByText(/Uang tersedia/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Monthly/ })).toBeNull()
    expect(screen.queryByText(/surplus/i)).toBeNull()
    expect(screen.queryByText(/debt-to-asset/)).toBeNull()
  })

  it('empty monthly data still renders Beranda honestly', async () => {
    renderApp([])
    expect(await screen.findByText(/Uang tersedia/)).toBeInTheDocument()
    expect(screen.getByText(/Belum ada tagihan atau transaksi/))
      .toBeInTheDocument()
  })
})
