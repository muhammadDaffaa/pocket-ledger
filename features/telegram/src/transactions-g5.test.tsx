import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import AddForm from './AddForm'
import App from './App'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
  delete window.Telegram
})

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
  { account_id: 1, name: 'BCA', balance_as_of: 1000000 },
  { account_id: 4, name: 'Cash', balance_as_of: 0 },
]
const parents = [{
  id: 9, name: 'Food', tx_type: 'EXPENSE', ceiling: 500000, actual: 100000,
  remaining: 400000, utilization: 20, children: [],
}]

describe('G5 Sheet replaces native confirm on Transactions/Add', () => {
  it('cancel queue: Sheet opens, Keep keeps queue, confirm clears', async () => {
    vi.stubGlobal('fetch', vi.fn(async () =>
      new Response(JSON.stringify(formData),
        { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider>
      <AddForm initData="signed-test" accounts={accounts} balance={1000000}
        budgetParents={parents} onDone={() => {}} />
    </ToastProvider>)
    expect(await screen.findByText(/Tambah transaksi/)).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '25000' } })
    fireEvent.click(screen.getByRole('button', { name: /Tambah ke antrean/ }))
    expect(await screen.findByText(/Antrean \(1\)/)).toBeInTheDocument()
    // BrandLogo (decorative, account name is adjacent text) in queue row.
    expect(document.querySelector('.pl-queue-row .pl-brand img'))
      .not.toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /Batalkan antrean/ }))
    const sheet = await screen.findByRole('dialog',
      { name: /Batalkan semua 1 item antrean/ })
    expect(sheet).toHaveAttribute('aria-modal', 'true')
    // Safe default: focus starts on the keep/cancel action.
    expect(screen.getByRole('button', { name: /Tetap antre/ }))
      .toHaveFocus()
    fireEvent.click(screen.getByRole('button', { name: /Tetap antre/ }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText(/Antrean \(1\)/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Batalkan antrean/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: /Batalkan semua/ }))
    expect(screen.queryByText(/Antrean \(1\)/)).not.toBeInTheDocument()
    expect(await screen.findByText(/Queue cancelled/)).toBeInTheDocument()
  })

  it('delete transaction: Sheet cancel keeps, confirm deletes', async () => {
    const tx = {
      id: 5, tx_type: 'EXPENSE', tx_date: '2026-12-27',
      description: 'Kopi', category_id: 9,
      movements: [{ account_id: 1, account: 'BCA', balance_delta: -25000 }],
    }
    const summary = {
      environment: 'test', user: { first_name: 'Alex' },
      position: {
        available_balance: 100000, tracked_assets: 100000,
        tracked_liabilities: 0, tracked_net_worth: 100000,
        asset_accounts: [{ account_id: 1, name: 'BCA', subtype: 'SAVINGS', balance_as_of: 100000, currency: 'IDR' }],
        liability_accounts: [],
      },
      budget: null, budgets: [], budget_periods: [], goals: [],
      monthly: [], recent: [tx], recent_total: 1,
    }
    window.Telegram = { WebApp: {
      colorScheme: 'light', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    } }
    const deletes: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return new Response(JSON.stringify(formData),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (init?.method === 'DELETE') {
        deletes.push(u)
        return new Response(JSON.stringify({ ok: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (u.includes('/history')) {
        return new Response(JSON.stringify({
          items: [tx], total: 1, page: 1, page_size: 20, pages: 1,
          daily_subtotals: [{ tx_date: tx.tx_date, income: 0,
            expense: 25000, net: -25000 }],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response(JSON.stringify(summary),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    render(<ToastProvider><App /></ToastProvider>)
    await screen.findByText(/Uang tersedia/)
    fireEvent.click(screen.getByRole('button', { name: /Transaksi/ }))
    // Hapus lewat swipe kiri -> Hapus -> sheet konfirmasi.
    const row = (await screen.findByRole('button',
      { name: /Ubah transaksi Kopi/ })).closest('.v3-tx-front') as HTMLElement
    fireEvent.pointerDown(row, { clientX: 300 })
    fireEvent.pointerMove(row, { clientX: 200 })
    fireEvent.pointerUp(row)
    fireEvent.click(screen.getByRole('button',
      { name: 'Hapus transaksi Kopi' }))
    const sheet = await screen.findByRole('dialog',
      { name: /Hapus transaksi "Kopi"/ })
    expect(sheet).toHaveTextContent(/Saldo dan alokasi akan kembali/)
    expect(screen.getByRole('button', { name: /^Tetap simpan$/ })).toHaveFocus()
    fireEvent.click(screen.getByRole('button', { name: /^Tetap simpan$/ }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(deletes).toHaveLength(0)
    expect(screen.getByText(/Kopi/)).toBeInTheDocument()

    fireEvent.pointerDown(row, { clientX: 300 })
    fireEvent.pointerMove(row, { clientX: 200 })
    fireEvent.pointerUp(row)
    fireEvent.click(screen.getByRole('button',
      { name: 'Hapus transaksi Kopi' }))
    fireEvent.click(await screen.findByRole('button',
      { name: /^Hapus$/ }))
    await vi.waitFor(() => expect(deletes).toHaveLength(1))
    expect(await screen.findByText(/dihapus\. Saldo kembali/))
      .toBeInTheDocument()
  })
})
