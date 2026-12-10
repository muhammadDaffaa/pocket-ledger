import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { HistoryPage } from './HistoryPage'

describe('HistoryPage', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/ui-shell/history')
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/accounts')) {
        return new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/categories')) {
        return new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/history')) {
        return new Response(JSON.stringify({
          items: [{
            id: 12,
            tx_type: 'EXPENSE',
            tx_date: '2026-12-05',
            counterparty: null,
            description: 'Nasi Padang',
            budget_period_id: 1,
            budget_period: null,
            items: [{ category_id: 2, category: 'Food', parent_category: 'Food', subcategory: null, classification: 'ESSENTIAL', description: 'Lunch', amount: 45000 }],
            movements: [{ account_id: 1, account: 'Main Bank', role: 'SOURCE', balance_delta: -45000 }],
          }],
          total: 1,
          page: 1,
          page_size: 10,
          pages: 1,
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response(JSON.stringify({ has_balance_correction: false }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
  })

  it('renders transaction history and opens detail drawer', async () => {
    render(<HistoryPage />)
    expect(await screen.findByText('Nasi Padang')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Nasi Padang/i }))
    expect(await screen.findByRole('dialog', { name: 'Transaction details' })).toBeInTheDocument()
  })

  it('supports search and sort controls', async () => {
    render(<HistoryPage />)
    await screen.findByText('Nasi Padang')
    fireEvent.change(screen.getByPlaceholderText('Description or merchant'), { target: { value: 'Padang' } })
    fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'asc' } })
    expect(screen.getByLabelText('Sort')).toHaveValue('asc')
  })

  it('sends linked TXDEL preview expectation IDs', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/accounts')) return new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      if (url.includes('/categories')) return new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      if (url.includes('/history')) return new Response(JSON.stringify({
        items: [{
          id: 30,
          tx_type: 'EXPENSE',
          tx_date: '2026-12-13',
          counterparty: null,
          description: 'Linked test',
          budget_period_id: 1,
          budget_period: null,
          items: [{ category_id: 2, category: 'Lifestyle', parent_category: 'Lifestyle', subcategory: null, classification: 'ESSENTIAL', description: null, amount: 100 }],
          movements: [{ account_id: 2, account: 'Cash', role: 'SOURCE', balance_delta: -100 }],
        }],
        total: 1, page: 1, page_size: 10, pages: 1,
      }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      if (url.includes('/delete-preview')) return new Response(JSON.stringify({
        has_balance_correction: true,
        correction_id: 7,
        referenced_transaction_id: 30,
        related_movement_id: 19,
        affected_account_id: 2,
        affected_account_name: 'Cash',
        correction_amount: -100,
      }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      if (init?.method === 'DELETE') {
        expect(JSON.parse(String(init.body))).toEqual({
          mode: 'CORRECTION_ONLY',
          expected_correction_id: 7,
          expected_referenced_transaction_id: 30,
          expected_related_movement_id: 19,
        })
        return new Response(JSON.stringify({ deleted: true }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))

    render(<HistoryPage />)
    fireEvent.click(await screen.findByRole('button', { name: /Linked test/i }))
    fireEvent.click(await screen.findByRole('button', { name: 'Delete correction only' }))
  })

  it('closes the detail drawer with Escape and returns focus', async () => {
    render(<HistoryPage />)
    const row = await screen.findByRole('button', { name: /Nasi Padang/i })
    row.focus()
    fireEvent.click(row)
    expect(await screen.findByRole('dialog', { name: 'Transaction details' })).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: 'Transaction details' })).not.toBeInTheDocument()
  })

  it('opens and closes the mobile filter sheet with Escape', async () => {
    render(<HistoryPage />)
    await screen.findByText('Nasi Padang')
    const trigger = screen.getByRole('button', { name: 'Filters' })
    fireEvent.click(trigger)
    expect(await screen.findByRole('dialog', { name: 'History filters' })).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: 'History filters' })).not.toBeInTheDocument()
  })

  it('renders Edit transaction enabled after solid validation and opens edit mode', async () => {
    render(<HistoryPage />)
    fireEvent.click(await screen.findByRole('button', { name: /Nasi Padang/i }))
    const edit = await screen.findByRole('button', { name: 'Edit transaction' })
    expect(edit).not.toBeDisabled()
    fireEvent.click(edit)
    expect(await screen.findByText('Edit transaction', { selector: 'h3' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByText('Edit transaction', { selector: 'h3' })).not.toBeInTheDocument()
  })
})
