import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

const json = (body: unknown, status = 200) => new Response(
  JSON.stringify(body),
  { status, headers: { 'Content-Type': 'application/json' } })

const anakAccounts = [
  { account_id: 4, name: 'Anak’s Saving RDPU', balance_as_of: 150000,
    subtype: 'SAVINGS_FUND', currency: 'IDR',
    description: 'Ajaib · Sucorinvest Sharia Money Market Fund',
    reserved: true, active: true },
  { account_id: 8, name: 'Anak’s Saving IDX', balance_as_of: 4000000,
    subtype: 'SAVINGS_FUND', currency: 'IDR', description: 'Stockbit',
    reserved: true, active: true },
  { account_id: 9, name: 'Anak’s Saving US', balance_as_of: 4999,
    subtype: 'SAVINGS_FUND', currency: 'USD', description: 'Ajaib · AMDY',
    reserved: true, active: true },
] as never[]

const educationGoal = {
  id: 1, name: 'Education', account_id: 4,
  account_name: 'Anak’s Saving RDPU, Anak’s Saving IDX, Anak’s Saving US',
  account_ids: [4, 8, 9],
  linked_accounts: [
    { account_id: 4, name: 'Anak’s Saving RDPU',
      description: 'Ajaib · Sucorinvest Sharia Money Market Fund',
      currency: 'IDR', balance: 150000, balance_idr: 150000,
      reserved: true, active: true },
    { account_id: 8, name: 'Anak’s Saving IDX', description: 'Stockbit',
      currency: 'IDR', balance: 4000000, balance_idr: 4000000,
      reserved: true, active: true },
    { account_id: 9, name: 'Anak’s Saving US', description: 'Ajaib · AMDY',
      currency: 'USD', balance: 4999, balance_idr: 900000,
      reserved: true, active: true },
  ],
  fx: { pair: 'USDIDR', rate: 18420, rate_date: '2026-12-18',
        source: 'Frankfurter (ECB)', fetched_at: null, stale: true },
  conversion_missing: false,
  target_amount: 500000000, target_date: null, current_saved: 5050000,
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
        account_name: 'Anak’s Saving IDX, Anak’s Saving US',
        account_ids: [8, 9],
        account_names: ['Anak’s Saving IDX', 'Anak’s Saving US'],
        linked_accounts: educationGoal.linked_accounts.slice(1),
        previous_account_id: 4,
        previous_account_name: educationGoal.account_name,
        previous_account_ids: [4, 8, 9],
        previous_account_names: ['Anak’s Saving RDPU',
          'Anak’s Saving IDX', 'Anak’s Saving US'],
        removed_account_ids: [4], unlinked: false,
        target_amount: 500000000, target_date: null })
    }))

    render(<ToastProvider><Settings initData="x"
      accounts={anakAccounts} liabilities={[]}
      goals={[educationGoal]} onDone={() => {}} /></ToastProvider>)

    fireEvent.click(await screen.findByRole('button', { name: /My Savings Goals/ }))
    expect(await screen.findByText(/Anak’s Saving RDPU · 📍 Ajaib · Sucorinvest Sharia Money Market Fund · Rp150\.000/))
      .toBeInTheDocument()
    expect(screen.getByText(/Anak’s Saving US · 📍 Ajaib · AMDY · \$49\.99 ≈ Rp900\.000 est\./))
      .toBeInTheDocument()
    expect(screen.getByText(/stale rate/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Edit savings goal Education' }))
    expect(screen.getByRole('dialog',
      { name: 'Edit savings goal Education' })).toBeInTheDocument()
    const rdpu = screen.getByLabelText('Link Anak’s Saving RDPU to Education')
    expect(rdpu).toBeChecked()
    expect(screen.getByLabelText('Link Anak’s Saving IDX to Education'))
      .toBeChecked()
    expect(screen.getByLabelText('Link Anak’s Saving US to Education'))
      .toBeChecked()
    expect(screen.getByText('📍 Stockbit')).toBeInTheDocument()
    expect(screen.getByText('📍 Ajaib · AMDY')).toBeInTheDocument()
    expect(screen.getByLabelText('Target amount in rupiah'))
      .toHaveValue('Rp500.000.000')
    fireEvent.click(rdpu)
    fireEvent.click(screen.getByRole('button', { name: 'Save savings goal' }))

    expect(await screen.findByText(
      /linked to Anak’s Saving IDX, Anak’s Saving US; unlinked Anak’s Saving RDPU/))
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
      accounts={anakAccounts} liabilities={[]} goals={[]}
      onDone={() => {}} /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button',
      { name: /New Savings Goal/ }))
    fireEvent.change(screen.getByLabelText('Goal name'),
      { target: { value: 'Education' } })
    fireEvent.click(screen.getByLabelText(
      'Link Anak’s Saving RDPU to new savings goal'))
    fireEvent.click(screen.getByLabelText(
      'Link Anak’s Saving US to new savings goal'))
    fireEvent.change(screen.getByLabelText('Target amount in rupiah'),
      { target: { value: '500000000' } })
    fireEvent.click(screen.getByRole('button',
      { name: 'Add Savings Goal' }))
    expect(await screen.findByText(
      /linked to Anak’s Saving RDPU, Anak’s Saving US \(now reserved\)/))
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
        return json({ id: 4, name: 'Anak’s Saving RDPU',
          subtype: 'SAVINGS_FUND', is_reserved: true, active: true,
          description: null, currency: 'IDR' })
      }
      return json({ id: 10, description: 'dana pendidikan' }, 201)
    }))
    const accounts = [
      { ...anakAccounts[0] as object, description: 'dana pendidikan' },
    ] as never[]
    render(<ToastProvider><Settings initData="x"
      accounts={accounts} liabilities={[]} goals={[]}
      onDone={() => {}} /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button',
      { name: /My Accounts/ }))
    expect(await screen.findByText(/dana pendidikan/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Account actions for Anak’s Saving RDPU' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Edit account Anak’s Saving RDPU' }))
    const editDescription = screen.getByLabelText('Location / account (optional)')
    expect(editDescription).toHaveValue('dana pendidikan')
    fireEvent.change(editDescription, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save account' }))
    expect(await screen.findByText(/Account Anak’s Saving RDPU updated/))
      .toBeInTheDocument()
    expect(JSON.parse(calls[0].body).description).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /New Account/ }))
    fireEvent.change(screen.getByLabelText('New account'),
      { target: { value: 'Tabungan Baru' } })
    fireEvent.change(screen.getByLabelText('Location / account (optional)'),
      { target: { value: 'dana pendidikan' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add Account' }))
    expect(await screen.findByText(/Account Tabungan Baru added/))
      .toBeInTheDocument()
    expect(JSON.parse(calls[1].body).description)
      .toBe('dana pendidikan')
  })
})

import App from './App'

describe('savings goal actions on Budget (not Home v3)', () => {
  it('shows breakdown and edit/delete on the Budget goal row', async () => {
    ;(window as never as { Telegram: unknown }).Telegram = { WebApp: {
      colorScheme: 'light', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    } }
    const summary = {
      environment: 'production', user: { first_name: 'Alex' },
      position: {
        available_balance: 0, tracked_assets: 4150000,
        tracked_liabilities: 0, tracked_net_worth: 4150000,
        asset_accounts: anakAccounts,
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
    // Home v3: no Savings Goals card; goals live in Insight/Budget.
    expect(await screen.findByText(/Available balance/)).toBeInTheDocument()
    expect(screen.queryByText('Savings Goals')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /^Budget$/ }))
    fireEvent.click(await screen.findByRole('tab', { name: 'Budget' }))
    fireEvent.click(await screen.findByRole('button',
      { name: /Set up budget/ }))
    expect(await screen.findByText('Savings Goals')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Savings Goals/ }))
    expect(screen.getByText(/Anak’s Saving IDX · 📍 Stockbit · Rp4\.000\.000/))
      .toBeInTheDocument()
    expect(screen.getByText(/Anak’s Saving US · 📍 Ajaib · AMDY · \$49\.99/))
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
