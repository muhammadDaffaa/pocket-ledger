import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

describe('editable categories + compact account rows', () => {
  it('renames/reparents a category via PATCH and rows are compact', async () => {
    const calls: { url: string; method: string; body: string }[] = []
    let cats = [
      { id: 1, name: 'Food', tx_type: 'EXPENSE', parent_category_id: null, active: true },
      { id: 2, name: 'Groceries', tx_type: 'EXPENSE', parent_category_id: null, active: true },
      { id: 3, name: 'Transport', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    ]
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return new Response(JSON.stringify({ categories: cats,
          budget_period_id: 1, writes_enabled: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      calls.push({ url: u, method: String(init?.method), body: String(init?.body ?? '') })
      const b = JSON.parse(String(init?.body))
      cats = cats.map((c) => c.id === 2 ? { ...c, name: b.name,
        tx_type: b.tx_type, parent_category_id: b.parent_category_id } : c)
      return new Response(JSON.stringify({ id: 2, ...b }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const accounts = [{ account_id: 7, name: "Anak's Saving RDPU",
      subtype: 'SAVINGS', balance_as_of: 150000, currency: 'IDR',
      reserved: true, active: true,
      description: 'Ajaib · Sucorinvest Sharia Money Market Fund' }] as never[]
    render(<ToastProvider><Settings initData="x" accounts={accounts}
      liabilities={[]} onDone={() => {}} /></ToastProvider>)

    fireEvent.click(await screen.findByRole('button', { name: /My Accounts/ }))
    const row = (await screen.findByText(/Sucorinvest/)).closest('.pl2-acc-row')
    expect(row).not.toBeNull()
    expect(row!.tagName).toBe('BUTTON')

    fireEvent.click(screen.getByRole('button', { name: /My Categories/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Category actions for Groceries' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Edit category Groceries' }))
    const name = screen.getByLabelText(/Category name/)
    fireEvent.change(name, { target: { value: 'Belanja Dapur' } })
    fireEvent.change(screen.getByLabelText(/Parent/), { target: { value: '1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save category' }))

    expect(await screen.findByText(/Category Belanja Dapur updated/)).toBeInTheDocument()
    expect(calls).toEqual([{ url: '/api/miniapp/categories/2', method: 'PATCH',
      body: JSON.stringify({ name: 'Belanja Dapur', tx_type: 'EXPENSE',
        parent_category_id: 1 }) }])
  })
})
