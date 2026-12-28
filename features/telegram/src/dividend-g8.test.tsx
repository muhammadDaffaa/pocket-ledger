import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
import DividendCard from './DividendCard'
import type { DividendSummary } from './api'

// G8: mark-received via Sheet (last native confirm() retired);
// hero counts verified RECEIVED only, EXPECTED stays separate.
const summary: DividendSummary = {
  year: 2026,
  received_ytd_idr: 1_250_000,
  expected_total_idr: 420_000,
  target_idr: 5_000_000,
  target_percent: 25,
  estimate_monthly_idr: 139_167,
  estimate_inputs: { received_ytd_idr: 1_250_000,
                     expected_total_idr: 420_000, months: 12 },
  yield_status: 'MISSING',
  next: [
    { id: 3, ticker: 'DUMMY-A', amount_idr: 250_000,
      status: 'EXPECTED', cum_date: '2027-01-10',
      pay_date: '2027-01-28', received_date: null, note: null },
  ],
  received_count: 2,
  holdings: { count: 0, groups: [] },
  journey: {
    total_received_idr: 1_250_000, received_count: 2,
    months_active: 2,
    monthly: [
      { month: '2026-06', amount_idr: 600_000,
        cumulative_idr: 600_000 },
      { month: '2026-09', amount_idr: 650_000,
        cumulative_idr: 1_250_000 },
    ],
    first_received: { date: '2026-06-10', ticker: 'DUMMY-C',
                      amount_idr: 600_000 },
    best_month: { month: '2026-09', amount_idr: 650_000 },
  },
}

describe('G8 Journey Sheet + RECEIVED-only hero', () => {
  it('hero is RECEIVED total; expected never added in', () => {
    render(<DividendCard initData="x" dividend={summary}
      isTest onChanged={() => {}} />)
    // Journey hero + YTD hero both show the RECEIVED total.
    expect(screen.getAllByText('Rp1.250.000').length)
      .toBeGreaterThanOrEqual(2)
    // Received + expected combined figure must not appear.
    expect(screen.queryByText('Rp1.670.000')).not.toBeInTheDocument()
    expect(screen.getByText(/Total dividends received \(verified\)/))
      .toBeInTheDocument()
    expect(screen.getByText('Expected')).toBeInTheDocument()
    expect(document.querySelector('[class*="tma-"]')).toBeNull()
  })

  it('mark-received: Sheet cancel = no call, confirm = one POST',
    async () => {
      const fetchMock = vi.fn(async (_url: unknown) => ({
        ok: true, json: async () => ({ already_received: false }),
      }))
      vi.stubGlobal('fetch', fetchMock)
      const onChanged = vi.fn()
      render(<DividendCard initData="x" dividend={summary}
        isTest onChanged={onChanged} />)

      fireEvent.click(screen.getByRole('button',
        { name: 'Mark received' }))
      const dialog = await screen.findByRole('dialog')
      expect(dialog).toHaveTextContent(/account balances do not change/)
      // Safe default: initial focus on Cancel.
      expect(screen.getByRole('button', { name: 'Cancel' }))
        .toHaveFocus()
      fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      expect(fetchMock).not.toHaveBeenCalled()

      fireEvent.click(screen.getByRole('button',
        { name: 'Mark received' }))
      await screen.findByRole('dialog')
      // Sheet confirm shares the label; it is the second match.
      const confirms = screen.getAllByRole('button',
        { name: 'Mark received' })
      fireEvent.click(confirms[confirms.length - 1])
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
      expect(String(fetchMock.mock.calls[0][0]))
        .toContain('/api/miniapp/dividends/3/receive')
      await waitFor(() => expect(onChanged).toHaveBeenCalled())
    })
})
