import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import AddForm from './AddForm'
import RecentHistory from './RecentHistory'
import ReimbursementPanel, { ReimbursementStrip } from './Reimbursement'
import { resetMaskedForTests, setMasked } from './privacy'
import { splitPayment } from './reimbursement'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals(); resetMaskedForTests()
})

const json = (body: unknown, status = 200) => new Response(
  JSON.stringify(body),
  { status, headers: { 'Content-Type': 'application/json' } })

const claim = (over: Record<string, unknown> = {}) => ({
  id: 1, claimant: 'istri', amount: 300000,
  purchase_date: '2026-12-20', category_id: 9,
  category_name: 'Groceries', description: 'Belanja dapur',
  status: 'UNPAID', status_label: 'Belum dibayar',
  settled_amount: 0, outstanding_amount: 300000,
  waived_amount: 0, cancelled_amount: 0,
  expense_transaction_id: 50, created_by_actor: '123',
  created_at: '2026-12-20T00:00:00', settlements: [],
  notifications: [], ...over,
})

describe('splitPayment (partial / exact / overpay)', () => {
  it('splits against outstanding, claim never negative', () => {
    expect(splitPayment(200000, 300000)).toEqual(
      { repay: 200000, gift: 0, remainingAfter: 100000,
        kind: 'partial' })
    expect(splitPayment(300000, 300000)).toEqual(
      { repay: 300000, gift: 0, remainingAfter: 0, kind: 'exact' })
    expect(splitPayment(400000, 300000)).toEqual(
      { repay: 300000, gift: 100000, remainingAfter: 0,
        kind: 'overpay' })
    expect(splitPayment(0, 300000).kind).toBe('invalid')
  })
})

describe('home strip visibility + mask', () => {
  it('hidden at zero, shown masked when privacy eye on', () => {
    const { rerender } = render(
      <ReimbursementStrip amount={0} claimCount={0}
        onOpen={() => {}} />)
    expect(screen.queryByText(/Wife reimbursement/))
      .not.toBeInTheDocument()
    rerender(<ReimbursementStrip amount={300000} claimCount={2}
      onOpen={() => {}} />)
    expect(screen.getByText(/Wife reimbursement/))
      .toHaveTextContent('Rp300.000')
    expect(screen.getByText(/Wife reimbursement/))
      .toHaveTextContent('2 claims')
    setMasked(true)
    rerender(<ReimbursementStrip amount={300000} claimCount={2}
      onOpen={() => {}} />)
    expect(screen.getByText(/Wife reimbursement/))
      .toHaveTextContent('Rp••••••')
    expect(screen.getByText(/Wife reimbursement/))
      .not.toHaveTextContent('300.000')
  })
})

const formData = {
  environment: 'test',
  categories: [
    { id: 9, name: 'Groceries', tx_type: 'EXPENSE',
      parent_category_id: null, active: true },
  ],
  budget_period_id: 1,
  budget_periods: [{ id: 1, start_date: '2026-11-25',
    end_date: '2026-12-24', overall_limit: 0, is_current: true }],
  writes_enabled: true,
}
const accounts = [
  { account_id: 1, name: 'BCA', balance_as_of: 2450000 },
]

describe("Add Expense — Wife's money (reimbursement)", () => {
  it('hides account picker, confirm shows payable, posts claim', async () => {
    const posts: { url: string; body: Record<string, unknown> }[] = []
    vi.stubGlobal('fetch', vi.fn(
      async (url: string, init?: RequestInit) => {
        const u = String(url)
        if (u.includes('/form-data')) return json(formData)
        if (u.includes('/reimbursement/claims')
            && init?.method === 'POST') {
          posts.push({ url: u,
            body: JSON.parse(String(init.body ?? '{}')) })
          return json({ ...claim(),
            duplicate_warning: { claim_ids: [7],
              message: 'Klaim mirip sudah ada (nominal+tanggal sama)' },
            budget_period_id: 1, notifications: [] }, 201)
        }
        if (u.includes('/reimbursement/claims')) {
          return json({ claims: [claim()],
            outstanding_total: 600000, outstanding_count: 2 })
        }
        throw new Error(`unexpected ${u}`)
      }))
    render(<ToastProvider>
      <AddForm initData="signed-test" accounts={accounts}
        balance={2450000}
        budgetParents={[{ id: 9, name: 'Groceries',
          tx_type: 'EXPENSE', ceiling: 1000000, actual: 100000,
          remaining: 900000, utilization: 10, children: [] }]}
        onDone={() => {}} />
    </ToastProvider>)
    expect(await screen.findByText(/Tambah transaksi/))
      .toBeInTheDocument()
    expect(screen.getByLabelText(/^Akun/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Lainnya/ }))
    fireEvent.change(screen.getByLabelText('Dibayar pakai'),
      { target: { value: 'wife' } })
    // Account picker gone; no wife account/balance anywhere.
    expect(screen.queryByLabelText(/^Akun/))
      .not.toBeInTheDocument()
    expect(screen.queryByText(/wife's balance Rp/i))
      .not.toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('50000'),
      { target: { value: '300000' } })
    fireEvent.click(screen.getByRole('button',
      { name: /Catat klaim reimbursement istri/ }))
    const card = await screen.findByRole('dialog',
      { name: /Konfirmasi transaksi/ })
    expect(card).toHaveTextContent(/Jadi utang reimbursement istri/)
    expect(card).toHaveTextContent(/Rp300\.000/)
    expect(card).toHaveTextContent(/Groceries sisa setelah/)
    expect(card).toHaveTextContent(/Rp600\.000/)
    expect(posts).toHaveLength(0)
    fireEvent.click(screen.getByRole('button',
      { name: /Konfirmasi simpan/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0].body).toMatchObject({
      amount: 300000, category_id: 9 })
    expect(posts[0].body).not.toHaveProperty('account_id')
    expect(String(posts[0].body.idempotency_key).length)
      .toBeGreaterThanOrEqual(16)
    // Success popup: amount + remaining claim total; duplicate warn.
    expect(await screen.findByText(/Wife reimbursement claim recorded/))
      .toHaveTextContent(/Total unpaid wife reimbursement Rp600\.000 \(2 claims\)/)
    expect(await screen.findByText(/A similar claim already exists/))
      .toBeInTheDocument()
  })
})

function renderPanel(settleResult: Record<string, unknown>) {
  const posts: { url: string; body: Record<string, unknown> }[] = []
  const detail = claim()
  vi.stubGlobal('fetch', vi.fn(
    async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.endsWith('/reimbursement/claims')) {
        return json({ claims: [
          claim({ id: 2, purchase_date: '2026-12-21',
            description: 'Kedua', amount: 100000,
            outstanding_amount: 100000 }),
          detail,
        ], outstanding_total: 400000, outstanding_count: 2 })
      }
      if (u.includes('/settlements') && init?.method === 'POST') {
        posts.push({ url: u,
          body: JSON.parse(String(init.body ?? '{}')) })
        return json(settleResult, 201)
      }
      if (u.endsWith('/reimbursement/claims/1')) return json(detail)
      throw new Error(`unexpected ${u}`)
    }))
  render(<ToastProvider>
    <ReimbursementPanel initData="signed-test"
      sources={[{ account_id: 1, name: 'BCA', balance: 2450000,
                  isLiability: false }]}
      liquidTotal={2450000} onBack={() => {}} onChanged={() => {}} />
  </ToastProvider>)
  return posts
}

describe('claim list + detail + pay sheet', () => {
  it('list oldest first with chips; detail renders amounts', async () => {
    renderPanel({})
    const rows = await screen.findAllByRole('button',
      { name: /Claim Groceries/ })
    expect(rows).toHaveLength(2)
    // Oldest (20 Dec, Belanja dapur) first despite server order.
    expect(rows[0]).toHaveTextContent(/Belanja dapur/)
    expect(rows[0]).toHaveTextContent(/Unpaid/)
    fireEvent.click(rows[0])
    expect(await screen.findByText(/Claim amount/))
      .toBeInTheDocument()
    expect(screen.getByText(/Remaining reimbursement debt/))
      .toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Pay wife/ }))
      .toHaveTextContent(/Rp300\.000/)
  })

  it('pay sheet live split partial/exact/overpay + confirm + success popup', async () => {
    const posts = renderPanel({
      settlement: { id: 5, claim_id: 1, amount_paid: 400000,
        repay_amount: 300000, gift_amount: 100000,
        excess_as: 'gift', paid_date: '2026-12-20',
        source_account_id: 1, source_account_name: 'BCA',
        method: 'transfer', note: null, repay_transaction_id: 60,
        gift_transaction_id: 61, gift_category_created: true,
        created_by_actor: '123', created_at: null },
      claim: claim({ status: 'PAID', status_label: 'Lunas',
        settled_amount: 300000, outstanding_amount: 0 }),
      repay_amount: 300000, gift_amount: 100000,
      gift_category_created: true,
      gift_ceiling: { category_id: 30,
        category_name: 'Hadiah / uang saku istri',
        ceiling_set: false, ceiling_amount: null,
        actual_after: 100000, remaining: null,
        budget_period_id: 1 },
      source_account_id: 1, source_balance_after: 2050000,
      liquid_total_after: 2050000, outstanding_after: 0,
      notifications: [],
    })
    fireEvent.click((await screen.findAllByRole('button',
      { name: /Claim Groceries/ }))[0])
    fireEvent.click(await screen.findByRole('button',
      { name: /Pay wife/ }))
    const amountInput = screen.getByLabelText(/Payment amount/)
    // Prefilled = remaining (exact).
    expect(amountInput).toHaveValue('300000')
    expect(screen.getByText(/Claim remaining after/)
      .closest('.pl-row')).toHaveTextContent(/Rp0 · Paid in full/)
    expect(screen.queryByText(/Gift \(default\)/))
      .not.toBeInTheDocument()
    // Partial.
    fireEvent.change(amountInput, { target: { value: '200000' } })
    expect(screen.getByText(/Claim remaining after/)
      .closest('.pl-row')).toHaveTextContent(/Rp100\.000/)
    expect(screen.queryByText(/Gift \/ allowance$/))
      .not.toBeInTheDocument()
    // Overpay: gift row + default note appear.
    fireEvent.change(amountInput, { target: { value: '400000' } })
    expect(screen.getByText(/Automatic breakdown/)).toBeInTheDocument()
    expect(screen.getByText(/Gift \(default\)/)).toBeInTheDocument()
    expect(screen.getByText(
      /Spending expense does not increase; the gift is recorded as a gift expense/))
      .toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: /Continue to confirmation/ }))
    const card = await screen.findByRole('dialog',
      { name: /Confirm payment to wife/ })
    expect(card).toHaveTextContent(/Claim repay/)
    expect(card).toHaveTextContent(/Hadiah \/ uang saku istri/)
    expect(card).toHaveTextContent(/BCA balance after/)
    expect(card).toHaveTextContent(/Rp2\.050\.000/)
    expect(card).toHaveTextContent(/Total liquid after/)
    expect(posts).toHaveLength(0)
    fireEvent.click(screen.getByRole('button',
      { name: /Confirm pay Rp400\.000/ }))
    await vi.waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0].body).toMatchObject({
      amount_paid: 400000, source_account_id: 1,
      excess_as: 'gift', method: 'transfer' })
    const toast = await screen.findByText(/Paid in full ✓ Paid Rp400\.000/)
    expect(toast).toHaveTextContent(/Repay Rp300\.000 \+ Gift Rp100\.000/)
    expect(toast).toHaveTextContent(/Claim remaining Rp0/)
    expect(toast).toHaveTextContent(/Gift ceiling not set/)
    expect(toast).toHaveTextContent(/BCA balance Rp2\.050\.000/)
    expect(toast).toHaveTextContent(/Total liquid Rp2\.050\.000/)
  })
})

describe('recent history reimbursement badges', () => {
  it('labels via wife / repay / gift legs, locks edit+delete', () => {
    render(<RecentHistory initData="signed-test"
      initialTotal={3} startOpen openSignal={0}
      onEdit={() => {}} onDelete={async () => true}
      onRefresh={() => {}}
      initialItems={[
        { id: 1, tx_type: 'EXPENSE', tx_date: '2026-12-20',
          description: 'Belanja dapur', category_id: 9,
          funding: 'wife_reimburse', reimbursement_claim_id: 1,
          items: [{ category_id: 9, amount: 300000 }],
          movements: [] },
        { id: 2, tx_type: 'TRANSFER', tx_date: '2026-12-25',
          description: null, category_id: null,
          funding: 'wife_reimburse_repay',
          movements: [{ account_id: 1, account: 'BCA',
                        balance_delta: -300000 }] },
        { id: 3, tx_type: 'EXPENSE', tx_date: '2026-12-25',
          description: null, category_id: 30,
          funding: 'wife_reimburse_gift',
          movements: [{ account_id: 1, account: 'BCA',
                        balance_delta: -100000 }] },
      ]} />)
    expect(screen.getByText('via wife')).toBeInTheDocument()
    expect(screen.getByText(/Wife reimbursement repay/))
      .toBeInTheDocument()
    expect(screen.getByText(/Gift \/ wife's allowance/))
      .toBeInTheDocument()
    expect(screen.getByText('-Rp300.000')).toBeInTheDocument()
    expect(screen.queryByRole('button',
      { name: /Edit transaction/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button',
      { name: /Delete transaction/ })).not.toBeInTheDocument()
  })
})
