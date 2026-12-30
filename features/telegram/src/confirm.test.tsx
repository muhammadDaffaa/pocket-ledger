import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import AddForm from './AddForm'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const formData = {
  environment: 'test',
  categories: [
    { id: 9, name: 'Food', tx_type: 'EXPENSE', parent_category_id: null, active: true },
    { id: 17, name: 'Transport', tx_type: 'EXPENSE', parent_category_id: null, active: true },
  ],
  budget_period_id: 1,
  budget_periods: [{ id: 1, start_date: '2026-11-25', end_date: '2026-12-24', overall_limit: 0, is_current: true }],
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

function renderForm(posts: unknown[], failPost = false) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).includes('/form-data')) {
      return new Response(JSON.stringify(formData),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    posts.push(JSON.parse(String(init?.body ?? '{}')))
    return failPost
      ? new Response(JSON.stringify({ detail: 'boom' }),
          { status: 500, headers: { 'Content-Type': 'application/json' } })
      : new Response(JSON.stringify({ id: 88 }),
          { status: 201, headers: { 'Content-Type': 'application/json' } })
  }))
  return render(
    <ToastProvider>
      <AddForm initData="signed-test" accounts={accounts} balance={1000000}
        budgetParents={parents} onDone={() => {}} />
    </ToastProvider>)
}

describe('quick-entry confirmation card (P0 phase 3)', () => {
  it('flags defaults, discard keeps input, confirm writes once', async () => {
    const posts: unknown[] = []
    renderForm(posts)
    expect(await screen.findByText(/Tambah transaksi/)).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '25000' } })
    fireEvent.click(screen.getByRole('button', { name: /Simpan transaksi/ }))
    const card = await screen.findByRole('dialog',
      { name: /Konfirmasi transaksi/ })
    expect(card).toHaveTextContent(/Bawaan — cek: akun, kategori, tanggal/)
    expect(card).toHaveTextContent(/Food sisa setelah/)
    expect(card).toHaveTextContent(/Rp375\.000/)
    // Only Confirm/Discard while card open (Alex UAT 19 Dec).
    expect(screen.queryByRole('button',
      { name: /Simpan transaksi/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button',
      { name: /Tambah ke antrean/ })).not.toBeInTheDocument()
    expect(posts).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: /Batal — kembali ke form/ }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByPlaceholderText('50000')).toHaveValue('25000')
    expect(posts).toHaveLength(0)

    // Touching category clears its default flag.
    fireEvent.click(screen.getByRole('button', { name: 'Transport' }))
    fireEvent.click(screen.getByRole('button', { name: /Simpan transaksi/ }))
    expect(await screen.findByRole('dialog'))
      .toHaveTextContent(/Bawaan — cek: akun, tanggal/)
    fireEvent.click(screen.getByRole('button', { name: /Konfirmasi simpan/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
  })

  it('failed save keeps card and input', async () => {
    const posts: unknown[] = []
    renderForm(posts, true)
    expect(await screen.findByText(/Tambah transaksi/)).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '25000' } })
    fireEvent.click(screen.getByRole('button', { name: /Simpan transaksi/ }))
    fireEvent.click(await screen.findByRole('button', { name: /Konfirmasi simpan/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(await screen.findByText(/Failed to save/)).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('50000')).toHaveValue('25000')
  })
  it('due-safety prefill: Repay linked, no write before confirm', async () => {
    const posts: Record<string, unknown>[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('/form-data')) {
        return new Response(JSON.stringify(formData),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      posts.push(JSON.parse(String(init?.body ?? '{}')))
      return new Response(JSON.stringify({ id: 99 }),
        { status: 201, headers: { 'Content-Type': 'application/json' } })
    }))
    render(<ToastProvider>
      <AddForm initData="signed-test" accounts={accounts}
        liabilities={[{ account_id: 7, name: 'CC BCA', balance_as_of: 900 }]}
        balance={1000000} budgetParents={parents} onDone={() => {}}
        initial={{ type: 'LIABILITY_REPAYMENT', amount: 900, accountId: 1,
          toAccountId: 7, description: 'CC BCA bill',
          date: '2026-12-19', recurringObligationId: 3,
          recurringDueDate: '2027-01-03', prefill: true }} />
    </ToastProvider>)
    expect(await screen.findByText(/Tambah transaksi/)).toBeInTheDocument()
    // Description prefilled with obligation name, not placeholder.
    expect(screen.getByPlaceholderText('Opsional'))
      .toHaveValue('CC BCA bill')
    fireEvent.click(screen.getByRole('button', { name: /Simpan transaksi/ }))
    const card = await screen.findByRole('dialog',
      { name: /Konfirmasi transaksi/ })
    expect(card).toHaveTextContent(/CC BCA/)
    expect(card).toHaveTextContent(/Bawaan — cek: akun/)
    expect(posts).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: /Konfirmasi simpan/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0]).toMatchObject({
      tx_type: 'LIABILITY_REPAYMENT', amount: 900, account_id: 1,
      to_account_id: 7, recurring_obligation_id: 3,
      recurring_due_date: '2027-01-03',
    })
  })

})
