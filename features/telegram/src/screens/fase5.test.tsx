import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from '../Settings'
import { ToastProvider } from '../toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

describe('settings v2 accounts + categories', () => {
  it('groups Usable/Locked/Debt, tap opens action sheet, categories collapse', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      String(url).includes('/form-data')
        ? new Response(JSON.stringify({
            categories: [
              { id: 11, name: 'Living TEST', tx_type: 'EXPENSE',
                parent_category_id: null, active: true },
              { id: 111, name: 'Groceries TEST', tx_type: 'EXPENSE',
                parent_category_id: 11, active: true },
            ],
            budget_period_id: 1, writes_enabled: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
        : new Response(JSON.stringify({ deleted: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider><Settings initData="x"
      accounts={[
        { account_id: 1, name: 'Bank TEST', subtype: 'SAVINGS',
          balance_as_of: 1000000, currency: 'IDR', active: true },
        { account_id: 2, name: 'Reserved TEST', subtype: 'SAVINGS',
          balance_as_of: 500000, currency: 'IDR', reserved: true,
          active: true },
        { account_id: 3, name: 'USD TEST', subtype: 'BROKERAGE',
          balance_as_of: 12345, currency: 'USD', active: true },
      ] as never[]}
      liabilities={[
        { account_id: 9, name: 'CC TEST', subtype: 'CREDIT_CARD',
          balance_as_of: 200000, active: true },
      ] as never[]}
      goals={[]} onDone={() => {}} /></ToastProvider>)

    fireEvent.click(await screen.findByRole('button',
      { name: /My Accounts/ }))
    expect(await screen.findByText(/Usable · 1/)).toBeInTheDocument()
    expect(screen.getByText(/Locked · 2/)).toBeInTheDocument()
    expect(screen.getByText(/Debt · 1/)).toBeInTheDocument()
    expect(screen.getByText(/USD, separate/)).toBeInTheDocument()

    // Tap row -> action sheet -> Delete -> confirmation sheet.
    fireEvent.click(screen.getByRole('button',
      { name: 'Account actions for Bank TEST' }))
    expect(await screen.findByRole('button',
      { name: 'Edit account Bank TEST' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Delete account Bank TEST' }))
    expect(await screen.findByRole('dialog',
      { name: /Delete account "Bank TEST"/ })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep' }))

    // Categories: children hidden until expanded.
    fireEvent.click(screen.getByRole('button', { name: /My Categories/ }))
    expect(await screen.findByText(/1 subcategories/)).toBeInTheDocument()
    expect(screen.queryByText('Groceries TEST')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Expand subcategories of Living TEST' }))
    expect(await screen.findByText('Groceries TEST')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Category actions for Groceries TEST' }))
    expect(await screen.findByRole('button',
      { name: 'Edit subcategory Groceries TEST' })).toBeInTheDocument()
    expect(screen.getByRole('button',
      { name: 'Delete subcategory Groceries TEST' })).toBeInTheDocument()
  })
})
