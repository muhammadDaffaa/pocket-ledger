import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => cleanup())
import DividendCard from './DividendCard'
import type { DividendSummary } from './api'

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
}

describe('DividendCard Variant A', () => {
  it('separates received, expected, estimate; yield MISSING', () => {
    render(<DividendCard initData="x" dividend={summary}
      isTest onChanged={() => {}} />)
    expect(screen.getByText(/Diterima YTD 2026 \(verified\)/))
      .toBeInTheDocument()
    expect(screen.getByText('TEST DUMMY')).toBeInTheDocument()
    expect(screen.getByText('MISSING')).toBeInTheDocument()
    expect(screen.getByText(/ESTIMATE/)).toBeInTheDocument()
    expect(screen.getByText('Received ≠ Expected ≠ Estimate'))
      .toBeInTheDocument()
    expect(screen.getByText('25%')).toBeInTheDocument()
  })

  it('draft requires review before any write', async () => {
    const fetchMock = vi.fn(async () => ({
      ok: true, json: async () => ({ id: 9 }),
    }))
    vi.stubGlobal('fetch', fetchMock)
    const onChanged = vi.fn()
    render(<DividendCard initData="x" dividend={summary}
      isTest onChanged={onChanged} />)
    fireEvent.click(screen.getByRole('button', { name: /Catat dividen/ }))
    fireEvent.change(screen.getByLabelText(/Ticker/),
      { target: { value: 'TESTX' } })
    fireEvent.change(screen.getByLabelText(/Nominal/),
      { target: { value: '100000' } })
    expect(fetchMock).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('Review draft'))
    expect(fetchMock).not.toHaveBeenCalled()
    expect(screen.getByText(/Confirm catatan dividen/))
      .toBeInTheDocument()
    fireEvent.click(screen.getByText('Confirm simpan'))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
    vi.unstubAllGlobals()
  })
})
