import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import RecurringCard from './RecurringCard'
import { ToastProvider } from './toast'
import type { RecurringCalendar } from './api'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
})

describe('G7 Sheet replaces native confirm on Settings/child cards', () => {
  it('delete account: Sheet cancel makes no call, confirm deletes once', async () => {
    const calls: { url: string; method: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), method: init?.method ?? 'GET' })
      return new Response(JSON.stringify(
        String(url).includes('/form-data')
          ? { categories: [], budget_period_id: 1, writes_enabled: true }
          : { deleted: true, deactivated: false }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const accounts = [{ account_id: 7, name: 'BCA', subtype: 'CHECKING',
      balance_as_of: 150000, currency: 'IDR', reserved: false,
      active: true }] as never[]
    render(<ToastProvider><Settings initData="x" accounts={accounts}
      liabilities={[]} onDone={() => {}} /></ToastProvider>)

    // BrandLogo attribution in expandable Settings About (V2.2 Phase B).
    fireEvent.click(screen.getByRole('button', { name: /About/ }))
    expect(screen.getByText(/idn-finlogos/)).toBeInTheDocument()
    expect(screen.getByText(/CC BY-NC 4\.0/)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /My Accounts/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Account actions for BCA' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Delete account BCA' }))
    const keep = await screen.findByRole('button', { name: 'Keep' })
    expect(keep).toHaveFocus()
    fireEvent.click(keep)
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(0)

    fireEvent.click(screen.getByRole('button',
      { name: 'Account actions for BCA' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Delete account BCA' }))
    fireEvent.click(await screen.findByRole('button',
      { name: /^Delete$/ }))
    await waitFor(() => expect(
      calls.filter((c) => c.method === 'DELETE')).toHaveLength(1))
    expect(calls.find((c) => c.method === 'DELETE')?.url)
      .toContain('/api/miniapp/accounts/7')
    expect(await screen.findByText(/Account BCA deleted/))
      .toBeInTheDocument()
  })

  it('delete recurring obligation: Sheet cancel keeps, confirm deletes', async () => {
    const calls: { url: string; method: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), method: init?.method ?? 'GET' })
      return new Response(JSON.stringify({ deleted: true }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const occ = {
      obligation_id: 1, name: 'PLN', date: '2026-12-20', amount: 500000,
      paid_amount: 0, remaining_amount: 500000,
      payment_status: 'unpaid' as const, status: 'upcoming' as const,
      overdue: false, days_late: 0, category_id: null, account_id: null,
      pay_type: 'EXPENSE' as const,
    }
    const calendar: RecurringCalendar = {
      period_start: '2026-12-01', period_end: '2026-12-31',
      today: '2026-12-15', total_period: 500000, total_remaining: 500000,
      remaining_count: 1, days: [],
      items: [{ id: 1, name: 'PLN', amount: 500000, due_day: 20,
        category_id: null, category_name: null, occurrences: [occ],
        next_due: '2026-12-20' }],
      remaining_items: [{ id: 1, name: 'PLN', amount: 500000, due_day: 20,
        category_id: null, category_name: null, occurrences: [occ],
        next_due: '2026-12-20' }],
      global_next_due: occ, overdue: [],
    }
    localStorage.setItem('pl-recurring-expanded', '1')
    render(<ToastProvider>
      <RecurringCard recurring={calendar} initData="x" onDone={() => {}}
        onAddTransaction={() => {}} />
    </ToastProvider>)

    fireEvent.click(await screen.findByRole('button',
      { name: 'Delete recurring PLN' }))
    const keep = await screen.findByRole('button', { name: 'Keep' })
    expect(keep).toHaveFocus()
    fireEvent.click(keep)
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(0)

    fireEvent.click(screen.getByRole('button',
      { name: 'Delete recurring PLN' }))
    fireEvent.click(await screen.findByRole('button',
      { name: /^Delete$/ }))
    await waitFor(() => expect(
      calls.filter((c) => c.method === 'DELETE')).toHaveLength(1))
    expect(calls[0].url).toContain('/api/miniapp/recurring-obligations/1')
  })
})
