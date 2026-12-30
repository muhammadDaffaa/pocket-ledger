import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { resetMaskedForTests } from './privacy'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
  resetMaskedForTests()
  delete window.Telegram
})

const LONG = 'Rekening Tabungan Keluarga Sangat Panjang Sekali Untuk Uji'
const summary = {
  environment: 'test', user: { first_name: 'Alex' },
  position: {
    available_balance: 123_456_789, tracked_assets: 123_456_789,
    tracked_liabilities: 119_745_669, tracked_net_worth: 3_711_120,
    asset_accounts: [
      { account_id: 1, name: LONG, subtype: 'SAVINGS',
        balance_as_of: 123_456_789, currency: 'IDR',
        opening_balance: 123_456_789, movement_count: 2 },
      { account_id: 2, name: 'KAS FISIK', subtype: 'CASH',
        balance_as_of: 0, currency: 'IDR',
        opening_balance: 0, movement_count: 0 },
      { account_id: 3, name: 'Investment US Stock', subtype: 'INVESTMENT',
        balance_as_of: 4999, currency: 'USD',
        opening_balance: 4999, movement_count: 1 },
    ],
    liability_accounts: [
      { account_id: 4, name: 'Car Debt', subtype: 'LOAN',
        balance_as_of: 115_560_000, currency: 'IDR' },
    ],
    fx_estimate: {
      rate: 18420, rate_date: '2026-12-18', source: 'Frankfurter (ECB)',
      stale: false, usd_cents: 4999, estimated_usd_idr: 920_816,
      estimated_total_assets: 124_377_605,
      estimated_net_worth: 4_631_936,
    },
  },
  budget: {
    period: { id: 10, start_date: '2026-11-25', end_date: '2026-12-24',
      overall_limit: 0, is_current: true },
    parents: [{ id: 1, name: 'Food', tx_type: 'EXPENSE', ceiling: 0,
      actual: 0, remaining: 0, utilization: null, children: [] }],
  },
  budgets: [
    { period: { id: 10, start_date: '2026-11-25', end_date: '2026-12-24',
        overall_limit: 0, is_current: true },
      parents: [{ id: 1, name: 'Food', tx_type: 'EXPENSE', ceiling: 0,
        actual: 0, remaining: 0, utilization: null, children: [] }] },
    { period: { id: 11, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 0, is_current: false },
      parents: [
        { id: 2, name: 'Food', tx_type: 'EXPENSE', ceiling: 0,
          actual: 0, remaining: 0, utilization: null, children: [] },
        { id: 3, name: 'Groceries', tx_type: 'EXPENSE', ceiling: 0,
          actual: 0, remaining: 0, utilization: null, children: [] },
      ] },
  ],
  budget_periods: [], goals: [], monthly: [],
  recent: [{ id: 9, tx_type: 'EXPENSE', tx_date: '2026-12-18',
    description: 'Belanja', category_id: 2,
    movements: [{ account_id: 1, account: LONG, balance_delta: -75_000 }] }],
  recurring: {
    period_start: '2026-12-01', period_end: '2026-12-31',
    today: '2026-12-19', total_period: 500_000,
    total_remaining: 500_000, remaining_count: 1,
    items: [{ id: 1, name: 'PLN token', amount: 500_000, due_day: 20,
      start_date: null, end_date: null, category_id: null,
      category_name: null, account_name: null,
      occurrences: [{ obligation_id: 1, name: 'PLN token',
        date: '2026-12-20', amount: 500_000, paid_amount: 0,
        remaining_amount: 500_000, payment_status: 'unpaid',
        status: 'upcoming', overdue: false, days_late: 0,
        category_id: null, account_id: null, pay_type: 'EXPENSE' }],
      next_due: '2026-12-20' }],
    remaining_items: [],
    global_next_due: { obligation_id: 1, name: 'PLN token',
      date: '2026-12-20', amount: 500_000, paid_amount: 0,
      remaining_amount: 500_000, payment_status: 'unpaid',
      status: 'upcoming', overdue: false, days_late: 0,
      category_id: null, account_id: null, pay_type: 'EXPENSE' },
    overdue: [],
    days: [],
  },
}

function stub() {
  window.Telegram = { WebApp: {
    colorScheme: 'light', themeParams: {}, initData: 'signed-test',
    ready: () => {}, expand: () => {},
  } }
  vi.stubGlobal('fetch', vi.fn(async (url: string) =>
    String(url).includes('/form-data')
      ? new Response(JSON.stringify({
          environment: 'test', categories: [], budget_period_id: 10,
          budget_periods: [], writes_enabled: true }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
      : new Response(JSON.stringify(summary),
        { status: 200, headers: { 'Content-Type': 'application/json' } })))
}

describe('setup checklist + balance mask', () => {
  it('shows derived checklist with progress; dismiss is session + reopen', async () => {
    stub()
    render(<ToastProvider><App /></ToastProvider>)
    expect(await screen.findByText(/Setup checklist/)).toBeInTheDocument()
    expect(screen.getByText(/Set ceilings · next period/)).toBeInTheDocument()
    expect(screen.getByText(/Food, Groceries/)).toBeInTheDocument()
    expect(screen.getByText(/Confirm opening balances/)).toBeInTheDocument()
    expect(screen.getByText(/XL Satu, Pulsa, Car installment/))
      .toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: /Setup .* percent/ }))
      .toBeInTheDocument()

    fireEvent.click(screen.getByRole('button',
      { name: /Hide setup checklist/ }))
    expect(screen.queryByText(/Set ceilings · next period/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: /Setup checklist .* Show/ }))
    expect(await screen.findByText(/Set ceilings · next period/))
      .toBeInTheDocument()
  })

  it('ceiling row jumps to Budget next period with editor expanded', async () => {
    stub()
    render(<ToastProvider><App /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button',
      { name: /Set ceilings · next period/ }))
    expect(await screen.findByText(/Budget · 25 Dec 2026/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Ceiling Food/)).toBeInTheDocument()
  })

  it('recurring row opens obligation form prefilled with expected name', async () => {
    stub()
    render(<ToastProvider><App /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button',
      { name: /Add monthly recurring/ }))
    const nameInput = await screen.findByLabelText(/^Name/)
    expect(nameInput).toHaveValue('XL Satu')
  })

  it('monkey toggle masks hero/accounts/recurring, no FX estimate, persists, unmasks', async () => {
    stub()
    render(<ToastProvider><App /></ToastProvider>)
    expect((await screen.findAllByText('Rp123.456.789')).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: /Accounts/ }))
    expect(screen.getAllByText(/\$49\.99/).length).toBeGreaterThan(0)

    const monkey = screen.getByRole('button', { name: 'Hide balances' })
    expect(monkey).toHaveAttribute('aria-pressed', 'false')
    expect(monkey.querySelector('[data-icon="eye"]')).not.toBeNull()
    expect(monkey).not.toHaveTextContent('👁️')
    fireEvent.click(monkey)
    expect(screen.getByRole('button', { name: 'Show balances' })
      .querySelector('[data-icon="eyeOff"]')).not.toBeNull()

    expect(screen.getByRole('button', { name: 'Show balances' }))
      .toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByText(/123\.456\.789/)).not.toBeInTheDocument()
    expect(screen.queryByText(/115\.560\.000/)).not.toBeInTheDocument()
    expect(screen.queryByText(/49\.99/)).not.toBeInTheDocument()
    expect(screen.queryByText(/920\.816/)).not.toBeInTheDocument()
    expect(screen.queryByText(/500\.000/)).not.toBeInTheDocument()
    expect(screen.getAllByText(/Rp••••••/).length).toBeGreaterThan(3)
    expect(screen.getAllByText(/\$••••/).length).toBeGreaterThan(0)
    // UI v2: no FX estimate on Home (actual broker figures only);
    // long account name still rendered.
    expect(screen.queryByText(/USD\/IDR/)).not.toBeInTheDocument()
    expect(screen.getByText(new RegExp(LONG))).toBeInTheDocument()
    expect(localStorage.getItem('pl-mask-balances')).toBe('1')

    fireEvent.click(screen.getByRole('button', { name: 'Show balances' }))
    expect((await screen.findAllByText('Rp123.456.789')).length).toBeGreaterThan(0)
    expect(localStorage.getItem('pl-mask-balances')).toBeNull()
  })

  it('masked Add form hides option balances but typed amount stays', async () => {
    stub()
    localStorage.setItem('pl-mask-balances', '1')
    // privacy module reads storage at import; toggle via UI instead
    render(<ToastProvider><App /></ToastProvider>)
    await screen.findByText(/Available/)
    fireEvent.click(screen.getByRole('button', { name: 'Hide balances' }))
    fireEvent.click(screen.getByRole('button', { name: /Add transaction/ }))
    const amount = await screen.findByLabelText(/Amount \(Rp\)/)
    fireEvent.change(amount, { target: { value: '75000' } })
    // Typed preview visible (user's own entry), balances masked.
    expect(screen.getByText('Rp75.000')).toBeInTheDocument()
    expect(screen.queryByText(/123\.456\.789/)).not.toBeInTheDocument()
    expect(screen.getAllByText(/Rp••••••/).length).toBeGreaterThan(0)
  })
})
