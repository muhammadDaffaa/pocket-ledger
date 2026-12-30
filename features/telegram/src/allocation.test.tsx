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
  it('no allocation card on Home; budget split stays in Insight', async () => {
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

    // Fase 2 Home: allocation card removed (Wallet/Insight fase
    // berikutnya); budget split below still verified.
    expect(await screen.findByText(/Available balance/)).toBeInTheDocument()
    expect(screen.queryByText(/Financial Allocation/)).toBeNull()

    fireEvent.click(await screen.findByRole('button', { name: /^Budget$/ }))
    fireEvent.click(await screen.findByRole('tab', { name: 'Budget' }))
    fireEvent.click(await screen.findByRole('button', { name: /Set up budget/ }))
    fireEvent.click(await screen.findByRole('button', { name: /^Details/ }))
    expect(await screen.findByText(/Spent/)).toBeInTheDocument()
    expect(screen.getByText(/Allocated/)).toBeInTheDocument()
    // Expense actual excludes allocation: Rp200.000, filled Rp2.500.000.
    expect(screen.getByText('Rp200.000')).toBeInTheDocument()
    expect(screen.getByText('Rp2.500.000')).toBeInTheDocument()
  })
})

import AddForm from './AddForm'

const formData = {
  environment: 'test',
  categories: [
    { id: 9, name: 'Food', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 17, name: 'Transport', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 34, name: 'Financial Allocation', tx_type: 'ALLOCATION', parent_category_id: null, active: true,
      suggested_accounts: [{ id: 3, name: 'Calm Fund', kind: 'ASSET' }] },
    { id: 35, name: 'Saving', tx_type: 'ALLOCATION', parent_category_id: 34, active: true },
    { id: 54, name: 'Car Installment', tx_type: 'ALLOCATION', parent_category_id: 17, active: true,
      suggested_accounts: [{ id: 9, name: 'Car Debt', kind: 'LIABILITY' }] },
  ],
  budget_period_id: 1,
  budget_periods: [{ id: 1, start_date: '2026-11-25', end_date: '2026-12-24', overall_limit: 0, is_current: true }],
  writes_enabled: true,
}
const accounts = [
  { account_id: 1, name: 'BCA', balance_as_of: 10000000 },
  { account_id: 3, name: 'Calm Fund', balance_as_of: 0 },
  { account_id: 4, name: 'Cash', balance_as_of: 0 },
]
const liabilities = [{ account_id: 9, name: 'Car Debt', balance_as_of: 50000000 }]

function renderAddForm(posts: unknown[]) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).includes('/form-data')) {
      return new Response(JSON.stringify(formData),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    posts.push(JSON.parse(String(init?.body ?? '{}')))
    return new Response(JSON.stringify({ id: 77 }),
      { status: 201, headers: { 'Content-Type': 'application/json' } })
  }))
  return render(
    <ToastProvider>
      <AddForm initData="signed-test" accounts={accounts}
        liabilities={liabilities} balance={10000000}
        budgetParents={[]} onDone={() => {}} />
    </ToastProvider>)
}

describe('allocation picker in Add transaction', () => {
  it('expense form never lists allocation; transfer suggestion pre-selects and can be cleared', async () => {
    const posts: Record<string, unknown>[] = []
    renderAddForm(posts)
    // Expense (default): no Allocation picker, no allocation options.
    expect(await screen.findByText(/Add transaction/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Allocation')).not.toBeInTheDocument()
    expect(screen.queryByRole('option', { name: /Financial Allocation/ }))
      .not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Transfer/ }))
    const picker = await screen.findByLabelText('Allocation') as HTMLSelectElement
    // Destination defaults to Calm Fund -> Financial Allocation.
    expect(picker.value).toBe('34')
    expect(screen.getByRole('option', { name: 'Transport › Car Installment' }))
      .toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'Food' })).not.toBeInTheDocument()

    // Destination without suggestion clears the pre-select.
    fireEvent.change(screen.getByLabelText(/To account/),
      { target: { value: '4' } })
    expect(picker.value).toBe('')
    // Back to Calm Fund re-suggests; user clears it manually.
    fireEvent.change(screen.getByLabelText(/To account/),
      { target: { value: '3' } })
    expect(picker.value).toBe('34')
    fireEvent.change(picker, { target: { value: '' } })
    expect(picker.value).toBe('')

    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '1000000' } })
    fireEvent.click(screen.getByRole('button', { name: /Save transaction/ }))
    // P0 phase 3: nothing writes before explicit Confirm.
    expect(posts).toHaveLength(0)
    fireEvent.click(await screen.findByRole('button', { name: /Confirm and save/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0].tx_type).toBe('TRANSFER')
    expect(posts[0].allocation_category_id).toBeNull()
  })

  it('repayment pre-selects Car Installment and sends the tag', async () => {
    const posts: Record<string, unknown>[] = []
    renderAddForm(posts)
    expect(await screen.findByText(/Add transaction/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Repay debt/ }))
    const picker = await screen.findByLabelText('Allocation') as HTMLSelectElement
    expect(picker.value).toBe('54')
    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '3210000' } })
    fireEvent.click(screen.getByRole('button', { name: /Save transaction/ }))
    // P0 phase 3: nothing writes before explicit Confirm.
    expect(posts).toHaveLength(0)
    fireEvent.click(await screen.findByRole('button', { name: /Confirm and save/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0].tx_type).toBe('LIABILITY_REPAYMENT')
    expect(posts[0].allocation_category_id).toBe(54)
    expect(posts[0].amount).toBe(3210000)
  })
})
