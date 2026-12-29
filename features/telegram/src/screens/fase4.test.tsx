import '@testing-library/jest-dom/vitest'
import {
  cleanup, fireEvent, render, screen, waitFor,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import TransactionsV2 from './transactions-v2'
import AddSheet from './add-sheet'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const page = {
  items: [
    { id: 1, tx_type: 'EXPENSE', tx_date: '2026-12-29',
      description: 'Groceries TEST', category_id: 111,
      items: [{ category_id: 111, category: 'Living / Groceries', amount: 100000 }],
      movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -100000 }] },
    { id: 2, tx_type: 'INCOME', tx_date: '2026-12-29',
      description: 'Salary TEST', category_id: 13,
      items: [{ category_id: 13, category: 'Salary', amount: 1000000 }],
      movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 1000000 }] },
    { id: 3, tx_type: 'TRANSFER', tx_date: '2026-12-28',
      description: 'Move TEST', category_id: null, items: [],
      movements: [
        { account_id: 1, account: 'Bank TEST', balance_delta: -500000 },
        { account_id: 3, account: 'Cash TEST', balance_delta: 500000 }] },
  ],
  total: 3, page: 1, page_size: 20, pages: 1,
  daily_subtotals: [
    { tx_date: '2026-12-29', income: 1000000, expense: 100000, net: 900000 },
    { tx_date: '2026-12-28', income: 0, expense: 0, net: 0 },
  ],
}

function stubFetch(urls: string[]) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    urls.push(String(url))
    const body = String(url).includes('/form-data')
      ? { categories: [
          { id: 11, name: 'Living', tx_type: 'EXPENSE', parent_category_id: null, active: true },
          { id: 111, name: 'Groceries', tx_type: 'EXPENSE', parent_category_id: 11, active: true },
        ], budget_period_id: 1, writes_enabled: true }
      : page
    return new Response(JSON.stringify(body),
      { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
}

describe('transactions v2', () => {
  it('groups by date with backend subtotal; filters hit the API', async () => {
    const urls: string[] = []
    stubFetch(urls)
    const onEdit = vi.fn()
    render(<TransactionsV2 initData="x" refreshSignal={0}
      accounts={[{ account_id: 1, name: 'Bank TEST' },
        { account_id: 3, name: 'Cash TEST' }]}
      onEdit={onEdit} onDelete={async () => true} />)
    expect(await screen.findByText('Groceries TEST')).toBeInTheDocument()
    expect(screen.getByText(/in Rp1\.000\.000 · out Rp100\.000/))
      .toBeInTheDocument()
    expect(screen.getByText(/Transfer · Bank TEST → Cash TEST/))
      .toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Filter by type'),
      { target: { value: 'EXPENSE' } })
    await waitFor(() => expect(urls.some(
      (u) => u.includes('tx_type=EXPENSE'))).toBe(true))
    fireEvent.change(screen.getByLabelText('Filter by account'),
      { target: { value: '3' } })
    await waitFor(() => expect(urls.some(
      (u) => u.includes('account_id=3'))).toBe(true))
    fireEvent.change(screen.getByLabelText('Filter by category'),
      { target: { value: '11' } })
    await waitFor(() => expect(urls.some(
      (u) => u.includes('category_id=11'))).toBe(true))

    fireEvent.click(screen.getByRole('button',
      { name: /Edit transaction Groceries TEST/ }))
    expect(onEdit).toHaveBeenCalledTimes(1)
  })

  it('empty state honest', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(
      JSON.stringify(String(url).includes('/form-data')
        ? { categories: [], budget_period_id: null, writes_enabled: true }
        : { items: [], total: 0, page: 1, page_size: 20, pages: 1,
            daily_subtotals: [] }),
      { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<TransactionsV2 initData="x" refreshSignal={0} accounts={[]}
      onEdit={() => {}} onDelete={async () => true} />)
    expect(await screen.findByText('No transactions yet'))
      .toBeInTheDocument()
  })
})

describe('add sheet', () => {
  it('dialog with close button and Escape', () => {
    const onClose = vi.fn()
    render(<AddSheet title="Add transaction" onClose={onClose}>
      <p>Form body</p>
    </AddSheet>)
    expect(screen.getByRole('dialog', { name: 'Add transaction' }))
      .toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Close add transaction' }))
    expect(onClose).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })
})
