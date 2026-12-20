import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

describe('savings goal edit/delete in Settings', () => {
  it('edits a goal and unlinks its account', async () => {
    const calls: { url: string; method: string; body: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return new Response(JSON.stringify({
          categories: [], budget_period_id: 1, writes_enabled: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      calls.push({ url: u, method: String(init?.method ?? 'GET'),
                   body: String(init?.body ?? '') })
      return new Response(JSON.stringify({
        id: 1, name: 'Education', account_id: null, account_name: null,
        previous_account_id: 4,
        previous_account_name: 'Hamzah’s Saving', unlinked: true,
        target_amount: 500000000, target_date: null }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))

    render(<ToastProvider><Settings initData="x"
      accounts={[{ account_id: 4, name: 'Hamzah’s Saving',
                   balance_as_of: 164943, subtype: 'SAVINGS',
                   reserved: true, active: true } as never]}
      liabilities={[]}
      goals={[{ id: 1, name: 'Education', account_id: 4,
                account_name: 'Hamzah’s Saving',
                target_amount: 500000000, target_date: null,
                current_saved: 164943 }]}
      onDone={() => {}} /></ToastProvider>)

    fireEvent.click(await screen.findByRole('button', { name: /My Savings Goals/ }))
    expect(await screen.findByText(/Hamzah’s Saving/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Edit savings goal Education' }))
    expect(screen.getByRole('dialog',
      { name: 'Edit savings goal Education' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Linked account'),
      { target: { value: '0' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save savings goal' }))

    expect(await screen.findByText(/unlinked from Hamzah’s Saving/))
      .toBeInTheDocument()
    expect(calls).toEqual([{
      url: '/api/miniapp/savings-goals/1', method: 'PATCH',
      body: JSON.stringify({
        name: 'Education', account_id: null,
        target_amount: 500000000, target_date: null }),
    }])
    expect(screen.getByRole('button',
      { name: 'Delete savings goal Education' })).toBeInTheDocument()
  })
})

import App from './App'

describe('savings goal actions on Home/Budget', () => {
  it('shows edit and delete directly on the Home goal row', async () => {
    ;(window as never as { Telegram: unknown }).Telegram = { WebApp: {
      colorScheme: 'light', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    } }
    const summary = {
      environment: 'production', user: { first_name: 'Alex' },
      position: {
        available_balance: 0, tracked_assets: 164943,
        tracked_liabilities: 0, tracked_net_worth: 164943,
        asset_accounts: [{ account_id: 4, name: 'Hamzah’s Saving',
          subtype: 'SAVINGS', balance_as_of: 164943, currency: 'IDR',
          reserved: true, active: true }],
        liability_accounts: [],
      },
      budget: null, budgets: [], budget_periods: [],
      goals: [{ id: 1, name: 'Education', account_id: 4,
                account_name: 'Hamzah’s Saving',
                target_amount: 500000000, target_date: null,
                current_saved: 164943 }],
      monthly: [], recent: [],
    }
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      String(url).includes('/form-data')
        ? new Response(JSON.stringify({ environment: 'production',
            categories: [], budget_period_id: null, budget_periods: [],
            writes_enabled: true }),
            { status: 200, headers: { 'Content-Type': 'application/json' } })
        : new Response(JSON.stringify(summary),
            { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider><App /></ToastProvider>)
    expect(await screen.findByText('🎯 Savings Goals')).toBeInTheDocument()
    expect(screen.getByRole('button',
      { name: 'Edit savings goal Education' })).toBeVisible()
    expect(screen.getByRole('button',
      { name: 'Delete savings goal Education' })).toBeVisible()
    fireEvent.click(screen.getByRole('button',
      { name: 'Edit savings goal Education' }))
    expect(screen.getByRole('dialog',
      { name: 'Edit savings goal Education' })).toBeInTheDocument()
    delete (window as never as { Telegram?: unknown }).Telegram
  })
})
