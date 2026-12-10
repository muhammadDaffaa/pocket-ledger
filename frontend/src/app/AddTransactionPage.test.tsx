import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { AddTransactionPage } from './AddTransactionPage'

describe('AddTransactionPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/accounts')) {
        return new Response(JSON.stringify([
          { id: 1, name: 'Main Bank', kind: 'ASSET', subtype: 'Checking', is_reserved: false, opening_balance: 100, opening_date: '2026-01-01', active: true, is_emergency_eligible: false },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/categories')) {
        return new Response(JSON.stringify([
          { id: 2, name: 'Lifestyle', tx_type: 'EXPENSE', active: true, parent_category_id: null, expense_classification: 'UNCLASSIFIED' },
          { id: 3, name: 'Salary', tx_type: 'INCOME', active: true, parent_category_id: null, expense_classification: 'UNCLASSIFIED' },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/budgets/current')) {
        return new Response(JSON.stringify({ period: { id: 1, start_date: '2026-12-01', end_date: '2026-12-31' } }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response(JSON.stringify({ id: 99 }), { status: 201, headers: { 'Content-Type': 'application/json' } })
    }))
  })

  it('renders the Expense form and supports switching modes', async () => {
    render(<AddTransactionPage />)
    expect(await screen.findByRole('heading', { name: 'Add transaction' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Income' }))
    expect(screen.getByText('Income category')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Transfer' }))
    expect(screen.getByText('From account')).toBeInTheDocument()
  })

  it('validates a positive amount before submit', async () => {
    render(<AddTransactionPage />)
    await screen.findByRole('heading', { name: 'Add transaction' })
    fireEvent.click(screen.getByRole('button', { name: 'Save expense' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('positive whole-Rupiah')
  })

  it('submits a valid Expense and shows success', async () => {
    render(<AddTransactionPage />)
    await screen.findByRole('heading', { name: 'Add transaction' })
    fireEvent.change(screen.getByPlaceholderText('0'), { target: { value: '45000' } })
    fireEvent.change(screen.getByText('Category').closest('label')!.querySelector('select')!, { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save expense' }))
    expect(await screen.findByText('Transaction saved')).toBeInTheDocument()
  })

  it('supports dynamic Add item and Add payment controls', async () => {
    render(<AddTransactionPage />)
    await screen.findByRole('heading', { name: 'Add transaction' })
    fireEvent.click(screen.getByRole('button', { name: 'Advanced options' }))
    fireEvent.click(screen.getByRole('button', { name: '+ Add item' }))
    fireEvent.click(screen.getByRole('button', { name: '+ Add payment account' }))
    expect(screen.getAllByText(/Item 2 category|Payment 2 account/).length).toBeGreaterThanOrEqual(1)
  })
})
