import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

const json = (body: unknown, status = 200) => new Response(
  JSON.stringify(body),
  { status, headers: { 'Content-Type': 'application/json' } })

const hamzahAccounts = [
  { account_id: 4, name: 'Hamzah’s Saving RDPU', balance_as_of: 164943,
    subtype: 'SAVINGS_FUND', currency: 'IDR',
    description: 'Ajaib · Sucorinvest Sharia Money Market Fund',
    reserved: true, active: true },
  { account_id: 8, name: 'Hamzah’s Saving IDX', balance_as_of: 4104892,
    subtype: 'SAVINGS_FUND', currency: 'IDR', description: 'Stockbit',
    reserved: true, active: true },
  { account_id: 9, name: 'Hamzah’s Saving US', balance_as_of: 4999,
    subtype: 'SAVINGS_FUND', currency: 'USD', description: 'Ajaib · AMDY',
    reserved: true, active: true },
] as never[]

const educationGoal = {
  id: 1, name: 'Education', account_id: 4,
  account_name: 'Hamzah’s Saving RDPU, Hamzah’s Saving IDX, Hamzah’s Saving US',
  account_ids: [4, 8, 9],
  linked_accounts: [
    { account_id: 4, name: 'Hamzah’s Saving RDPU',
      description: 'Ajaib · Sucorinvest Sharia Money Market Fund',
      currency: 'IDR', balance: 164943, balance_idr: 164943,
      reserved: true, active: true },
    { account_id: 8, name: 'Hamzah’s Saving IDX', description: 'Stockbit',
      currency: 'IDR', balance: 4104892, balance_idr: 4104892,
      reserved: true, active: true },
    { account_id: 9, name: 'Hamzah’s Saving US', description: 'Ajaib · AMDY',
      currency: 'USD', balance: 4999, balance_idr: 920816,
      reserved: true, active: true },
  ],
  fx: { pair: 'USDIDR', rate: 18420, rate_date: '2026-12-18',
        source: 'Frankfurter (ECB)', fetched_at: null, stale: true },
  conversion_missing: false,
  target_amount: 500000000, target_date: null, current_saved: 5190651,
}

describe('savings goal edit/delete in Settings', () => {
  it('shows breakdown and unlinks one of many accounts', async () => {
    const calls: { url: string; method: string; body: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return json({ categories: [], budget_period_id: 1,
                      writes_enabled: true })
      }
      calls.push({ url: u, method: String(init?.method ?? 'GET'),
                   body: String(init?.body ?? '') })
      return json({
        id: 1, name: 'Education', account_id: 8,
        account_name: 'Hamzah’s Saving IDX, Hamzah’s Saving US',
        account_ids: [8, 9],
        account_names: ['Hamzah’s Saving IDX', 'Hamzah’s Saving US'],
        linked_accounts: educationGoal.linked_accounts.slice(1),
        previous_account_id: 4,
        previous_account_name: educationGoal.account_name,
        previous_account_ids: [4, 8, 9],
        previous_account_names: ['Hamzah’s Saving RDPU',
          'Hamzah’s Saving IDX', 'Hamzah’s Saving US'],
        removed_account_ids: [4], unlinked: false,
        target_amount: 500000000, target_date: null })
    }))

    render(<ToastProvider><Settings initData="x"
      accounts={hamzahAccounts} liabilities={[]}
      goals={[educationGoal]} onDone={() => {}} /></ToastProvider>)

    fireEvent.click(await screen.findByRole('button', { name: /My Savings Goals/ }))
    expect(await screen.findByText(/Hamzah’s Saving RDPU · 📍 Ajaib · Sucorinvest Sharia Money Market Fund · Rp164\.943/))
      .toBeInTheDocument()
    expect(screen.getByText(/Hamzah’s Saving US · 📍 Ajaib · AMDY · \$49\.99 ≈ Rp920\.816 est\./))
      .toBeInTheDocument()
    expect(screen.getByText(/stale rate/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Edit savings goal Education' }))
    expect(screen.getByRole('dialog',
      { name: 'Edit savings goal Education' })).toBeInTheDocument()
    const rdpu = screen.getByLabelText('Link Hamzah’s Saving RDPU to Education')
    expect(rdpu).toBeChecked()
    expect(screen.getByLabelText('Link Hamzah’s Saving IDX to Education'))
      .toBeChecked()
    expect(screen.getByLabelText('Link Hamzah’s Saving US to Education'))
      .toBeChecked()
    expect(screen.getByText('📍 Stockbit')).toBeInTheDocument()
    expect(screen.getByText('📍 Ajaib · AMDY')).toBeInTheDocument()
    expect(screen.getByLabelText('Target amount in rupiah'))
      .toHaveValue('Rp500.000.000')
    fireEvent.click(rdpu)
    fireEvent.click(screen.getByRole('button', { name: 'Save savings goal' }))

    expect(await screen.findByText(
      /linked to Hamzah’s Saving IDX, Hamzah’s Saving US; unlinked Hamzah’s Saving RDPU/))
      .toBeInTheDocument()
    expect(calls).toEqual([{
      url: '/api/miniapp/savings-goals/1', method: 'PATCH',
      body: JSON.stringify({
        name: 'Education', account_ids: [8, 9],
        target_amount: 500000000, target_date: null }),
    }])
    expect(screen.getByRole('button',
      { name: 'Delete savings goal Education' })).toBeInTheDocument()
  })

  it('creates a goal with multiple linked accounts', async () => {
    const calls: { url: string; body: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return json({ categories: [], budget_period_id: 1,
                      writes_enabled: true })
      }
      calls.push({ url: u, body: String(init?.body ?? '') })
      return json({ id: 2, account_ids: [4, 9],
                    linked_accounts: [] }, 201)
    }))
    render(<ToastProvider><Settings initData="x"
      accounts={hamzahAccounts} liabilities={[]} goals={[]}
      onDone={() => {}} /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button',
      { name: /New Savings Goal/ }))
    fireEvent.change(screen.getByLabelText('Goal name'),
      { target: { value: 'Education' } })
    fireEvent.click(screen.getByLabelText(
      'Link Hamzah’s Saving RDPU to new savings goal'))
    fireEvent.click(screen.getByLabelText(
      'Link Hamzah’s Saving US to new savings goal'))
    fireEvent.change(screen.getByLabelText('Target amount in rupiah'),
      { target: { value: '500000000' } })
    fireEvent.click(screen.getByRole('button',
      { name: '🎯 Add Savings Goal' }))
    expect(await screen.findByText(
      /linked to Hamzah’s Saving RDPU, Hamzah’s Saving US \(now reserved\)/))
      .toBeInTheDocument()
    expect(calls).toEqual([{
      url: '/api/miniapp/savings-goals',
      body: JSON.stringify({
        name: 'Education', account_ids: [4, 9],
        target_amount: 500000000, target_date: null }),
    }])
  })

  it('shows, creates and clears optional account description', async () => {
    const calls: { url: string; method: string; body: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return json({ categories: [], budget_period_id: 1,
                      writes_enabled: true })
      }
      calls.push({ url: u, method: String(init?.method ?? 'GET'),
                   body: String(init?.body ?? '') })
      if (u.includes('/accounts/4')) {
        return json({ id: 4, name: 'Hamzah’s Saving RDPU',
          subtype: 'SAVINGS_FUND', is_reserved: true, active: true,
          description: null, currency: 'IDR' })
      }
      return json({ id: 10, description: 'dana pendidikan' }, 201)
    }))
    const accounts = [
      { ...hamzahAccounts[0] as object, description: 'dana pendidikan' },
    ] as never[]
    render(<ToastProvider><Settings initData="x"
      accounts={accounts} liabilities={[]} goals={[]}
      onDone={() => {}} /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button',
      { name: /My Accounts/ }))
    expect(await screen.findByText('dana pendidikan')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Edit account Hamzah’s Saving RDPU' }))
    const editDescription = screen.getByLabelText('Location / rekening (optional)')
    expect(editDescription).toHaveValue('dana pendidikan')
    fireEvent.change(editDescription, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save account' }))
    expect(await screen.findByText(/Account Hamzah’s Saving RDPU updated/))
      .toBeInTheDocument()
    expect(JSON.parse(calls[0].body).description).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /New Account/ }))
    fireEvent.change(screen.getByLabelText('New account'),
      { target: { value: 'Tabungan Baru' } })
    fireEvent.change(screen.getByLabelText('Location / rekening (optional)'),
      { target: { value: 'dana pendidikan' } })
    fireEvent.click(screen.getByRole('button', { name: '➕ Add Account' }))
    expect(await screen.findByText(/Account Tabungan Baru added/))
      .toBeInTheDocument()
    expect(JSON.parse(calls[1].body).description)
      .toBe('dana pendidikan')
  })
})

import App from './App'

describe('savings goal actions on Home/Budget', () => {
  it('shows breakdown and edit/delete on the Home goal row', async () => {
    ;(window as never as { Telegram: unknown }).Telegram = { WebApp: {
      colorScheme: 'light', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    } }
    const summary = {
      environment: 'production', user: { first_name: 'Alex' },
      position: {
        available_balance: 0, tracked_assets: 4269835,
        tracked_liabilities: 0, tracked_net_worth: 4269835,
        asset_accounts: hamzahAccounts,
        liability_accounts: [],
      },
      budget: null, budgets: [], budget_periods: [],
      goals: [educationGoal],
      monthly: [], recent: [],
    }
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      String(url).includes('/form-data')
        ? json({ environment: 'production', categories: [],
                 budget_period_id: null, budget_periods: [],
                 writes_enabled: true })
        : json(summary)))
    render(<ToastProvider><App /></ToastProvider>)
    expect(await screen.findByText('🎯 Savings Goals')).toBeInTheDocument()
    expect(screen.getByText(/Hamzah’s Saving IDX · 📍 Stockbit · Rp4\.104\.892/))
      .toBeInTheDocument()
    expect(screen.getByText(/Hamzah’s Saving US · 📍 Ajaib · AMDY · \$49\.99/))
      .toBeInTheDocument()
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
