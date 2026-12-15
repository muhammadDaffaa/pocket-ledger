import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import RecurringCard, { compactIdr } from './RecurringCard'
import { ToastProvider } from './toast'
import type { RecurringCalendar } from './api'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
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
      ? [{ id: 1, name: 'PLN', amount: 500_000 }]
      : iso === '2026-12-15' ? [{ id: 2, name: 'Pulsa', amount: 60_000 }] : [],
  }
})

const calendar: RecurringCalendar = {
  period_start: '2026-11-25', period_end: '2026-12-24',
  today: '2026-12-15', total_period: 910_000, total_remaining: 560_000,
  remaining_count: 2,
  items: [
    { id: 2, name: 'Pulsa', amount: 60_000, due_day: 15, category_id: null,
      category_name: null,
      occurrences: [{ date: '2026-12-15', status: 'today' as const }],
      next_due: '2026-12-15' },
  ],
  remaining_items: [
    { id: 2, name: 'Pulsa', amount: 60_000, due_day: 15, category_id: null,
      category_name: null,
      occurrences: [{ date: '2026-12-15', status: 'today' }],
      next_due: '2026-12-15' },
    { id: 1, name: 'PLN', amount: 500_000, due_day: 20, category_id: null,
      category_name: null,
      occurrences: [{ date: '2026-12-20', status: 'upcoming' }],
      next_due: '2026-12-20' },
  ],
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
    // Collapsed by default: totals visible, grid hidden until expanded.
    expect(screen.queryByText('500rb')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole(
      'button', { name: /Show calendar/ }))
    // Calendar month is the default view (Alex UAT 15 Dec 2026).
    expect(screen.getByText('December 2026')).toBeInTheDocument()
    expect(screen.getByText('-Rp560.000')).toBeInTheDocument()
    expect(screen.getByText('still due this month')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Payday period' }))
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
    expect(screen.getByText(/scheduled obligation/)).toBeInTheDocument()
    // Empty date shows a clear empty state.
    fireEvent.click(screen.getByLabelText('16 Dec'))
    expect(screen.getByText(/No transactions or scheduled/))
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
    expect(screen.getByText(/No recurring obligations yet/)).toBeInTheDocument()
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
    fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: '500000' } })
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
})
