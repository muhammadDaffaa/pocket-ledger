import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import AddForm from './AddForm'
import { editInitialFromTx } from './editTx'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const formData = {
  environment: 'test',
  categories: [
    { id: 9, name: 'Food', tx_type: 'EXPENSE', parent_category_id: null, active: true },
  ],
  budget_period_id: 1,
  budget_periods: [{ id: 1, start_date: '2026-12-25', end_date: '2027-01-24', overall_limit: 0, is_current: true }],
  writes_enabled: true,
}
const accounts = [
  { account_id: 1, name: 'BCA', balance_as_of: 4986584 },
  { account_id: 10, name: 'Jago', balance_as_of: 3984000 },
]
const liabilities = [
  { account_id: 5, name: 'CC BCA', subtype: 'CREDIT_CARD', balance_as_of: 913869 },
  { account_id: 2, name: 'Car Debt', subtype: 'LOAN', balance_as_of: 115560000 },
]
const parents = [{
  id: 9, name: 'Food', tx_type: 'EXPENSE', ceiling: 500000, actual: 0,
  remaining: 500000, utilization: 0, children: [],
}]

function stubFetch(posts: Record<string, unknown>[]) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).includes('/form-data')) {
      return new Response(JSON.stringify(formData),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    posts.push(JSON.parse(String(init?.body ?? '{}')))
    return new Response(JSON.stringify({ id: 90 }),
      { status: 201, headers: { 'Content-Type': 'application/json' } })
  }))
}

describe('expense paid by credit card (Alex 23 Dec 2026)', () => {
  it('CC BCA is in the expense picker, car loan is not; debt grows, balance stays', async () => {
    const posts: Record<string, unknown>[] = []
    stubFetch(posts)
    render(<ToastProvider>
      <AddForm initData="signed-test" accounts={accounts}
        liabilities={liabilities} balance={9030939} netWorth={5000000}
        budgetParents={parents} onDone={() => {}} />
    </ToastProvider>)
    expect(await screen.findByText(/Add transaction/)).toBeInTheDocument()
    const picker = screen.getByLabelText(/Account/) as HTMLSelectElement
    const labels = [...picker.options].map((o) => o.textContent)
    expect(labels.some((t) => t?.includes('CC BCA'))).toBe(true)
    expect(labels.some((t) => t?.includes('Car Debt'))).toBe(false)

    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '1279000' } })
    fireEvent.change(picker, { target: { value: '5' } })
    // Impact: CC debt 913.869 -> 2.192.869, total balance unchanged.
    expect(await screen.findByText(/2\.192\.869/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Save transaction/ }))
    const card = await screen.findByRole('dialog',
      { name: /Confirm transaction/ })
    expect(card).toHaveTextContent(/CC BCA/)
    expect(posts).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: /Confirm and save/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0]).toMatchObject({
      tx_type: 'EXPENSE', amount: 1279000, account_id: 5,
    })
  })

  it('switching away from Expense drops the CC source back to an asset', async () => {
    const posts: Record<string, unknown>[] = []
    stubFetch(posts)
    render(<ToastProvider>
      <AddForm initData="signed-test" accounts={accounts}
        liabilities={liabilities} balance={9030939}
        budgetParents={parents} onDone={() => {}} />
    </ToastProvider>)
    expect(await screen.findByText(/Add transaction/)).toBeInTheDocument()
    const picker = screen.getByLabelText(/Account/) as HTMLSelectElement
    fireEvent.change(picker, { target: { value: '5' } })
    expect(picker).toHaveValue('5')
    fireEvent.click(screen.getByRole('button', { name: /Income/ }))
    expect(screen.getByLabelText(/Account/)).toHaveValue('1')
  })

  it('editing a CC expense prefills CC BCA, not BCA (tx #35)', async () => {
    const initial = editInitialFromTx({
      id: 35, tx_type: 'EXPENSE', description: 'Bayar Kacamata,',
      amount: -1279000, category_id: 9, category_name: 'Lifestyle',
      movements: [{ account_id: 5, balance_delta: 1279000 }],
    }, '2026-12-23', new Set([5, 2]), 1)
    expect(initial).toMatchObject({ type: 'EXPENSE', accountId: 5 })

    const posts: Record<string, unknown>[] = []
    stubFetch(posts)
    render(<ToastProvider>
      <AddForm initData="signed-test" accounts={accounts}
        liabilities={liabilities} balance={9030939}
        budgetParents={parents} onDone={() => {}} initial={initial} />
    </ToastProvider>)
    expect(await screen.findByText(/Edit transaction/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Account/)).toHaveValue('5')
  })

  it('edit prefill: asset expense, transfer, and repay keep their accounts', () => {
    const liab = new Set([5, 2])
    expect(editInitialFromTx({
      id: 36, tx_type: 'EXPENSE', description: 'Bensin', amount: -30000,
      category_id: 9, category_name: 'Transport',
      movements: [{ account_id: 1, balance_delta: -30000 }],
    }, '2026-12-23', liab, 99)).toMatchObject(
      { type: 'EXPENSE', accountId: 1 })
    expect(editInitialFromTx({
      id: 40, tx_type: 'TRANSFER', description: '', amount: 4000000,
      category_id: null, category_name: null,
      movements: [
        { account_id: 1, balance_delta: -4000000 },
        { account_id: 10, balance_delta: 4000000 }],
    }, '2026-12-23', liab, 99)).toMatchObject(
      { type: 'TRANSFER', accountId: 1, toAccountId: 10 })
    expect(editInitialFromTx({
      id: 41, tx_type: 'TRANSFER', description: '', amount: 3200000,
      category_id: null, category_name: null,
      movements: [
        { account_id: 1, balance_delta: -3200000 },
        { account_id: 5, balance_delta: -3200000 }],
    }, '2026-12-23', liab, 99)).toMatchObject(
      { type: 'LIABILITY_REPAYMENT', accountId: 1, toAccountId: 5 })
  })
})
