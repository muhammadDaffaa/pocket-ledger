import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
  delete window.Telegram
})

const summary = {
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
    parents: [{
      id: 10, name: 'Food', ceiling: 500000, actual: 125000,
      remaining: 375000, utilization: 25, allocated: 200000,
      unallocated: 300000,
      children: [{ id: 11, name: 'Groceries', allocated: 200000, actual: 125000 }],
    }],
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
  goals: [], monthly: [], recent: [],
}

function stubFetch() {
  window.Telegram = {
    WebApp: {
      colorScheme: 'dark', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    },
  }
  const calls: { url: string; method: string }[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), method: init?.method ?? 'GET' })
    return new Response(JSON.stringify(
      String(url).includes('/summary') ? summary : { deleted: true, id: 2 }),
      { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
  return calls
}

async function openBudget() {
  render(<ToastProvider><App /></ToastProvider>)
  fireEvent.click(await screen.findByRole('button', { name: /^Insight$/ }))
  fireEvent.click(await screen.findByRole('tab', { name: 'Budget' }))
  fireEvent.click(await screen.findByRole('button', { name: /Set up budget/ }))
  expect(await screen.findByText(/^Remaining$/)).toBeInTheDocument()
}

describe('G6 Sheet replaces native confirm on Budget', () => {
  it('delete period: Sheet cancel makes no call, confirm deletes once', async () => {
    const calls = stubFetch()
    await openBudget()
    fireEvent.click(screen.getByRole('button', { name: /Budget Cycle/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: /Delete budget period 2026-12-25/ }))
    const sheet = await screen.findByRole('dialog',
      { name: /Delete budget period 25 Dec 2026/ })
    expect(sheet).toHaveAttribute('aria-modal', 'true')
    expect(screen.getByRole('button', { name: /^Keep$/ })).toHaveFocus()
    fireEvent.click(screen.getByRole('button', { name: /^Keep$/ }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(0)

    fireEvent.click(screen.getByRole('button',
      { name: /Delete budget period 2026-12-25/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: /^Delete$/ }))
    await waitFor(() => expect(
      calls.filter((c) => c.method === 'DELETE'
        && c.url.includes('/budget-period/1'))).toHaveLength(1))
    expect(await screen.findByText(/deleted, including its ceilings/))
      .toBeInTheDocument()
  })

  it('create next cycle: Sheet cancel makes no call, confirm creates', async () => {
    const calls = stubFetch()
    await openBudget()
    fireEvent.click(screen.getByRole('button',
      { name: /Create next payday cycle 25 Jan 2027/ }))
    expect(await screen.findByRole('dialog',
      { name: /Create the next payday cycle/ })).toBeInTheDocument()
    expect(screen.getByText(/ceilings will be copied/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /^Cancel$/ }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(calls.filter((c) => c.url.includes('/budget-period')
      && c.method === 'POST')).toHaveLength(0)

    fireEvent.click(screen.getByRole('button',
      { name: /Create next payday cycle 25 Jan 2027/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: /^Create cycle$/ }))
    await waitFor(() => expect(calls.filter(
      (c) => c.url.includes('/budget-period') && c.method === 'POST'))
      .toHaveLength(1))
  })
})
