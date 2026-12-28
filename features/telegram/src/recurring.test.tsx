import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import RecurringCard, { compactIdr, shiftMonth } from './RecurringCard'
import { ToastProvider } from './toast'
import type { RecurringCalendar, RecurringOccurrence } from './api'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const occ = (o: Partial<RecurringOccurrence>): RecurringOccurrence => ({
  obligation_id: 1, name: 'PLN', date: '2026-12-20', amount: 500_000,
  paid_amount: 0, remaining_amount: 500_000,
  payment_status: 'unpaid', status: 'upcoming', overdue: false,
  days_late: 0, category_id: null, account_id: null,
  pay_type: 'EXPENSE', ...o,
})
const days = Array.from({ length: 30 }, (_, i) => {
  const d = new Date(2026, 10, 25 + i)
  const iso = d.toISOString().slice(0, 10)
  return {
    date: iso, day: d.getDate(),
    is_today: iso === '2026-12-15', is_past: iso < '2026-12-15',
    total: iso === '2026-12-20' ? 500_000 : iso === '2026-12-15' ? 60_000 : 0,
    transactions: iso === '2026-12-20'
      ? [{ id: 7, tx_type: 'EXPENSE', description: 'Token PLN',
           amount: -500_000, category_name: 'Core Living' }]
      : [],
    items: iso === '2026-12-20'
      ? [occ({})]
      : iso === '2026-12-15' ? [occ({ obligation_id: 2, name: 'Pulsa', date: iso, amount: 60_000, remaining_amount: 60_000, status: 'today' })] : [],
  }
})

const calendar: RecurringCalendar = {
  period_start: '2026-11-25', period_end: '2026-12-24',
  today: '2026-12-15', total_period: 910_000, total_remaining: 560_000,
  remaining_count: 2,
  items: [
    { id: 2, name: 'Pulsa', amount: 60_000, due_day: 15, category_id: null,
      category_name: null,
      occurrences: [occ({ obligation_id: 2, name: 'Pulsa', date: '2026-12-15', amount: 60_000, remaining_amount: 60_000, status: 'today' })],
      next_due: '2026-12-15' },
  ],
  remaining_items: [
    { id: 2, name: 'Pulsa', amount: 60_000, due_day: 15, category_id: null,
      category_name: null,
      occurrences: [occ({ obligation_id: 2, name: 'Pulsa', date: '2026-12-15', amount: 60_000, remaining_amount: 60_000, status: 'today' })],
      next_due: '2026-12-15' },
    { id: 1, name: 'PLN', amount: 500_000, due_day: 20, category_id: null,
      category_name: null,
      occurrences: [occ({})],
      next_due: '2026-12-20' },
  ],
  global_next_due: occ({ obligation_id: 2, name: 'Pulsa',
    date: '2026-12-15', amount: 60_000, remaining_amount: 60_000,
    status: 'today' }),
  overdue: [],
  days,
}

const calendarMonth: RecurringCalendar = {
  ...calendar, period_start: '2026-12-01', period_end: '2026-12-31',
  total_period: 560_000,
}
const payload: RecurringCalendar = {
  ...calendar, views: { calendar: calendarMonth, payday: calendar },
}
const noop = () => {}

describe('RecurringCard', () => {
  it('compact amounts match the reference style', () => {
    expect(compactIdr(16_000)).toBe('16rb')
    expect(compactIdr(418_213)).toBe('418rb')
    expect(compactIdr(1_250_000)).toBe('1,3jt')
  })

  it('shows remaining total, due cells and remaining schedule', () => {
    render(<ToastProvider>
      <RecurringCard recurring={payload} initData="x" onDone={noop}
        onAddTransaction={noop} />
    </ToastProvider>)
    // Next due (today, Pulsa) visible without expanding the grid.
    expect(screen.getByText(/Next due/)).toBeInTheDocument()
    expect(screen.getByText(/Pulsa/)).toBeInTheDocument()
    // Collapsed by default: totals visible, grid hidden until expanded.
    expect(screen.queryByText('500rb')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole(
      'button', { name: /Calendar ▾/ }))
    // Calendar month is the default view (Alex UAT 15 Dec 2026).
    expect(screen.getAllByText('December 2026').length)
      .toBeGreaterThan(1)
    expect(screen.getByText('-Rp560.000')).toBeInTheDocument()
    expect(screen.getByText('still due this month')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Payday' }))
    expect(screen.getByText('still due this period')).toBeInTheDocument()
    expect(screen.getByText(/Period 25 Nov/)).toBeInTheDocument()
    expect(screen.getByText('500rb')).toBeInTheDocument()
    expect(screen.getByText('60rb')).toBeInTheDocument()
    expect(screen.getByText(/2 schedules/)).toBeInTheDocument()
    expect(screen.getByLabelText(/20 Dec: PLN/)).toBeInTheDocument()
    // Tapping a date shows actual transactions + scheduled, distinct.
    fireEvent.click(screen.getByLabelText(/20 Dec: PLN/))
    expect(screen.getByText(/Token PLN/)).toBeInTheDocument()
    expect(screen.getByText(/actual/)).toBeInTheDocument()
    expect(screen.getByText(/· Unpaid/)).toBeInTheDocument()
    // Empty date shows a clear empty state.
    fireEvent.click(screen.getByLabelText('16 Dec'))
    expect(screen.getByText(/Nothing due/))
      .toBeInTheDocument()
  })

  it('empty state invites adding, invents nothing', () => {
    render(<ToastProvider>
      <RecurringCard onAddTransaction={noop}
        recurring={{ ...calendarMonth, items: [],
        remaining_items: [], total_period: 0, total_remaining: 0,
        remaining_count: 0,
        days: days.map((d) => ({ ...d, total: 0, items: [] })) }}
        initData="x" onDone={() => {}} />
    </ToastProvider>)
    expect(screen.getByText(/No recurring yet/)).toBeInTheDocument()
  })

  it('save posts and toasts success; invalid input toasts failure', async () => {
    const fetchMock = vi.fn(async (url: string) => new Response(
      JSON.stringify(url.includes('form-data')
        ? { categories: [], budget_period_id: 1, writes_enabled: true }
        : { id: 9 }),
      { status: 201, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    const onDone = vi.fn()
    const onAddTransaction = vi.fn()
    render(<ToastProvider>
      <RecurringCard recurring={payload} initData="x" onDone={onDone}
        onAddTransaction={onAddTransaction} />
    </ToastProvider>)
    // Header + Add goes straight to add-transaction (Alex UAT).
    fireEvent.click(screen.getByRole('button', { name: '＋ Add' }))
    expect(onAddTransaction).toHaveBeenCalledTimes(1)
    // Obligation form lives on the secondary affordance.
    fireEvent.click(screen.getByRole(
      'button', { name: /Add recurring obligation/ }))
    fireEvent.click(await screen.findByRole(
      'button', { name: /Save recurring obligation/ }))
    expect(await screen.findByTestId('toast-error'))
      .toHaveTextContent(/Failed to save recurring obligation/)
    fireEvent.change(screen.getByLabelText(/Name/), { target: { value: 'PLN' } })
    fireEvent.change(screen.getByLabelText(/Monthly amount/), { target: { value: '500000' } })
    fireEvent.change(screen.getByLabelText(/Due day/), { target: { value: '20' } })
    fireEvent.click(screen.getByRole(
      'button', { name: /Save recurring obligation/ }))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(await screen.findByTestId('toast-success'))
      .toHaveTextContent(/PLN Rp500\.000 due every day 20 saved/)
    const post = fetchMock.mock.calls.find(
      ([url]) => String(url).includes('recurring-obligations'))
    expect(post).toBeTruthy()
  })

  it('month navigation fetches the selected month window', async () => {
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(shiftMonth('2027-01', -1)).toBe('2026-12')
    const jan: RecurringCalendar = {
      ...calendarMonth, period_start: '2027-01-01',
      period_end: '2027-01-31', total_period: 500_000,
      total_remaining: 500_000, remaining_count: 1,
      days: Array.from({ length: 31 }, (_, i) => ({
        date: `2027-01-${String(i + 1).padStart(2, '0')}`, day: i + 1,
        is_today: false, is_past: false,
        total: i === 19 ? 500_000 : 0, transactions: [],
        items: i === 19 ? [occ({})] : [],
      })),
      remaining_items: [{
        id: 1, name: 'PLN', amount: 500_000, due_day: 20,
        category_id: null, category_name: null,
        occurrences: [occ({ date: '2027-01-20' })],
        next_due: '2027-01-20',
      }],
    }
    const fetchMock = vi.fn(async (url: string) => new Response(
      JSON.stringify(jan),
      { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    render(<ToastProvider>
      <RecurringCard recurring={payload} initData="x" onDone={noop}
        onAddTransaction={noop} />
    </ToastProvider>)
    // Chronological picker defaults to the current month.
    const picker = screen.getByLabelText('Select calendar month')
    expect((picker as HTMLSelectElement).value).toBe('2026-12')
    fireEvent.click(screen.getByRole('button', { name: 'Next month' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(String((fetchMock.mock.calls as unknown[][])[0][0]))
      .toContain('recurring-calendar?view=calendar')
    expect(String((fetchMock.mock.calls as unknown[][])[0][0]))
      .toContain('month=2027-01')
    await waitFor(() => expect(
      screen.getAllByText('January 2027').length).toBeGreaterThan(1))
    expect(screen.getByText(/still due in January 2027/))
      .toBeInTheDocument()
    const expandBtn = screen.queryByRole(
      'button', { name: /Calendar ▾/ })
    if (expandBtn) fireEvent.click(expandBtn)
    expect(screen.getByLabelText(/20 Jan: PLN/)).toBeInTheDocument()
    // Today resets to the current month without another fetch need.
    fireEvent.click(screen.getByRole('button', { name: 'Today' }))
    await waitFor(() => expect(
      screen.getAllByText('December 2026').length).toBeGreaterThan(1))
    expect(screen.getByText('still due this month')).toBeInTheDocument()
  })
  it('calendar date panel: tap transaction edits, trash deletes', async () => {
    const onEdit = vi.fn(); const onDone = vi.fn()
    const fetchMock = vi.fn(async () => ({
      ok: true, json: async () => ({ deleted: 7 }),
    }))
    vi.stubGlobal('fetch', fetchMock)
    render(<ToastProvider>
      <RecurringCard recurring={payload} initData="x" onDone={onDone}
        onAddTransaction={noop} onEditTransaction={onEdit}
        onAddOnDate={noop} />
    </ToastProvider>)
    const expandBtn = screen.queryByRole('button', { name: /Calendar ▾/ })
    if (expandBtn) fireEvent.click(expandBtn)
    fireEvent.click(screen.getByLabelText(/20 Dec: PLN/))
    fireEvent.click(screen.getByRole('button',
      { name: /Edit transaction Token PLN/ }))
    expect(onEdit).toHaveBeenCalledWith(
      expect.objectContaining({ id: 7 }), '2026-12-20')
    fireEvent.click(screen.getByRole('button',
      { name: /Delete transaction Token PLN/ }))
    // G7: Sheet confirmation instead of native confirm().
    fireEvent.click(await screen.findByRole('button',
      { name: /🗑️ Delete/ }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(String((fetchMock.mock.calls as unknown[][])[0][0]))
      .toContain('/api/miniapp/transactions/7')
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(screen.getByRole('button',
      { name: /Add on 20 Dec/ })).toBeInTheDocument()
  })
  it('due safety: overdue strip tap pays; paid occurrence labelled', () => {
    const onPay = vi.fn()
    const late = occ({ obligation_id: 9, name: 'Late bill',
      date: '2026-12-10', amount: 100_000, remaining_amount: 100_000,
      status: 'past', overdue: true, days_late: 5 })
    const paid = occ({ obligation_id: 10, name: 'Paid bill',
      date: '2026-12-12', amount: 50_000, paid_amount: 50_000,
      remaining_amount: 0, payment_status: 'paid', status: 'past' })
    render(<ToastProvider>
      <RecurringCard initData="x" onDone={noop} onAddTransaction={noop}
        onPayObligation={onPay}
        recurring={{ ...payload, overdue: [late],
          global_next_due: occ({ date: '2027-01-03', name: 'CC BCA' }),
          views: { calendar: { ...calendarMonth, items: [{
            id: 10, name: 'Paid bill', amount: 50_000, due_day: 12,
            category_id: null, category_name: null,
            occurrences: [paid], next_due: null }] },
            payday: calendar } }} />
    </ToastProvider>)
    // Overdue wins over future next due, visible while collapsed.
    const strip = screen.getByRole('button', { name: /Pay Late bill/ })
    expect(strip).toHaveTextContent(/Overdue/)
    expect(strip).toHaveTextContent(/5d late/)
    fireEvent.click(strip)
    expect(onPay).toHaveBeenCalledWith(late)
    const expand2 = screen.queryByRole('button', { name: /Calendar ▾/ })
    if (expand2) fireEvent.click(expand2)
    expect(screen.getByText(/✓ Paid/)).toBeInTheDocument()
  })

})
