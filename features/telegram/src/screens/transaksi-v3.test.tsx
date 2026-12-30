import '@testing-library/jest-dom/vitest'
import {
  cleanup, fireEvent, render, screen, waitFor,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import TransaksiV3 from './transaksi-v3'
import TambahSheetV3 from './tambah-v3'
import AddForm from '../AddForm'
import { ToastProvider } from '../toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

// Dummy TEST figures only — never mockup/production numbers.
const page = {
  items: [
    { id: 1, tx_type: 'EXPENSE', tx_date: '2026-12-29',
      description: 'Belanja TEST', category_id: 111,
      items: [{ category_id: 111, category: 'Living / Groceries', amount: 100000 }],
      movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -100000 }] },
    { id: 2, tx_type: 'BALANCE_CORRECTION', tx_date: '2026-12-29',
      description: 'Koreksi TEST', category_id: null, items: [],
      movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 5000 }] },
    { id: 3, tx_type: 'INCOME', tx_date: '2026-12-28',
      description: 'Gaji TEST', category_id: 13,
      items: [{ category_id: 13, category: 'Salary', amount: 1000000 }],
      movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 1000000 }] },
  ],
  total: 3, page: 1, page_size: 20, pages: 1,
  daily_subtotals: [
    { tx_date: '2026-12-29', income: 0, expense: 100000, net: -100000 },
    { tx_date: '2026-12-28', income: 1000000, expense: 0, net: 1000000 },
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

describe('TransaksiV3', () => {
  it('grup tanggal, koreksi sembunyi default, chip filter ke API, swipe hapus', async () => {
    const urls: string[] = []
    stubFetch(urls)
    const onEdit = vi.fn()
    const onDelete = vi.fn(async () => true)
    render(<TransaksiV3 initData="x" refreshSignal={0}
      accounts={[{ account_id: 1, name: 'Bank TEST' }]}
      onEdit={onEdit} onDelete={onDelete} />)
    expect(await screen.findByText('Belanja TEST')).toBeInTheDocument()
    expect(screen.getByText(/Tuesday, 29 Dec 2026/)).toBeInTheDocument()
    expect(screen.getByText(/in Rp0 · out Rp100\.000/))
      .toBeInTheDocument()
    // Correction hidden by default, toggle shows it.
    expect(screen.queryByText('Koreksi TEST')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }))
    fireEvent.click(screen.getByRole('button',
      { name: /Show balance corrections \(1\)/ }))
    expect(screen.getByText('Koreksi TEST')).toBeInTheDocument()
    expect(screen.getByText(/Balance correction · Bank TEST/))
      .toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: /Hide balance corrections/ }))
    expect(screen.queryByText('Koreksi TEST')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Done/ }))

    // Filter chips hit the same history API params as v2.
    fireEvent.change(screen.getByLabelText('Transaction type'), { target: { value: 'EXPENSE' } })
    await waitFor(() => expect(urls.some(
      (u) => u.includes('tx_type=EXPENSE'))).toBe(true))
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }))
    fireEvent.change(screen.getByLabelText('Filter by account'), { target: { value: '1' } })
    await waitFor(() => expect(urls.some(
      (u) => u.includes('account_id=1'))).toBe(true))
    fireEvent.change(await screen.findByLabelText('Filter by category'), { target: { value: '11' } })
    await waitFor(() => expect(urls.some(
      (u) => u.includes('category_id=11'))).toBe(true))
    expect(screen.getByLabelText('Search transactions')).toBeInTheDocument()

    // Swipe left reveals Hapus; tap goes through onDelete
    // (App sheet konfirmasi + DELETE tidak berubah).
    const row = screen.getByRole('button',
      { name: /Edit transaction Belanja TEST/ })
      .closest('.v3-tx-front') as HTMLElement
    fireEvent.pointerDown(row, { clientX: 300 })
    fireEvent.pointerMove(row, { clientX: 200 })
    fireEvent.pointerUp(row)
    fireEvent.click(screen.getByRole('button',
      { name: /Delete transaction Belanja TEST/ }))
    await waitFor(() => expect(onDelete).toHaveBeenCalledTimes(1))
    expect(onEdit).not.toHaveBeenCalled()
  })

  it('empty state Bahasa', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(
      JSON.stringify(String(url).includes('/form-data')
        ? { categories: [], budget_period_id: null, writes_enabled: true }
        : { items: [], total: 0, page: 1, page_size: 20, pages: 1,
            daily_subtotals: [] }),
      { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<TransaksiV3 initData="x" refreshSignal={0} accounts={[]}
      onEdit={() => {}} onDelete={async () => true} />)
    expect(await screen.findByText(/No transactions yet/))
      .toBeInTheDocument()
  })
})

describe('Tambah v3', () => {
  it('sheet dialog + tutup + Escape', () => {
    const onClose = vi.fn()
    render(<TambahSheetV3 title="Add transaction" onClose={onClose}>
      <p>Isi form</p>
    </TambahSheetV3>)
    expect(screen.getByRole('dialog', { name: 'Add transaction' }))
      .toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Close add transaction' }))
    expect(onClose).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('nominal, kategori dropdown, Lainnya, Confirm -> POST sama', async () => {
    const posts: Record<string, unknown>[] = []
    vi.stubGlobal('fetch', vi.fn(
      async (url: string, init?: RequestInit) => {
        if (String(url).includes('/form-data')) {
          return new Response(JSON.stringify({
            environment: 'test',
            categories: [
              { id: 9, name: 'Makan TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
              { id: 17, name: 'Transport TEST', tx_type: 'EXPENSE', parent_category_id: null, active: true },
            ],
            budget_period_id: 1,
            budget_periods: [{ id: 1, start_date: '2026-12-25', end_date: '2027-01-24', overall_limit: 0, is_current: true }],
            writes_enabled: true,
          }), { status: 200, headers: { 'Content-Type': 'application/json' } })
        }
        posts.push(JSON.parse(String(init?.body ?? '{}')))
        return new Response(JSON.stringify({ id: 88 }),
          { status: 201, headers: { 'Content-Type': 'application/json' } })
      }))
    render(<ToastProvider>
      <TambahSheetV3 title="Add transaction" onClose={() => {}}>
        <AddForm initData="signed-test"
          accounts={[{ account_id: 1, name: 'Bank TEST', balance_as_of: 1000000 }]}
          balance={1000000} budgetParents={[]} onDone={() => {}} />
      </TambahSheetV3>
    </ToastProvider>)
    expect(await screen.findByText('Add transaction'))
      .toBeInTheDocument()
    // Lainnya collapsed: Paid with/tanggal/periode belum tampil.
    expect(screen.queryByLabelText('Paid with'))
      .not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /More/ }))
    expect(screen.getByLabelText('Paid with')).toBeInTheDocument()
    expect(screen.getByLabelText(/Date/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Budget period/)).toBeInTheDocument()

    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '25000' } })
    fireEvent.change(screen.getByLabelText('Category'),
      { target: { value: '17' } })
    expect(screen.getByLabelText('Category')).toHaveValue('17')
    fireEvent.click(screen.getByRole('button',
      { name: /Save transaction/ }))
    expect(await screen.findByRole('dialog',
      { name: /Confirm transaction/ })).toBeInTheDocument()
    expect(posts).toHaveLength(0)
    fireEvent.click(screen.getByRole('button',
      { name: /Confirm and save/ }))
    await waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0]).toMatchObject({
      tx_type: 'EXPENSE', amount: 25000, account_id: 1,
      category_id: 17, budget_period_id: 1,
    })
    expect(posts[0].idempotency_key).toBeTruthy()
  })
})
