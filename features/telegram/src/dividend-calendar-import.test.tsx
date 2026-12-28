import '@testing-library/jest-dom/vitest'
import {
  cleanup, fireEvent, render, screen, waitFor,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import DividendCard from './DividendCard'
import type { DividendSummary } from './api'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const base: DividendSummary = {
  year: 2026,
  received_ytd_idr: 600_000,
  expected_total_idr: 240_000,
  target_idr: null,
  target_percent: null,
  estimate_monthly_idr: 70_000,
  estimate_inputs: { received_ytd_idr: 600_000,
                     expected_total_idr: 240_000, months: 12 },
  yield_status: 'MISSING',
  next: [],
  received_count: 1,
  next_dividend: {
    id: 2, ticker: 'DUMB', amount_idr: 240_000, status: 'EXPECTED',
    cum_date: '2027-01-10', pay_date: '2027-01-28',
    received_date: null, note: null,
    days_until_cum: 12, days_until_pay: 30, overdue: false,
  },
  calendar: {
    undated_expected_count: 1,
    months: [
      { month: '2026-06', expected_idr: 0, expected_count: 0,
        received_idr: 600_000, received_count: 1,
        expected: [],
        received: [{ id: 1, ticker: 'DUMA', amount_idr: 600_000,
                     status: 'RECEIVED', cum_date: null,
                     pay_date: null, received_date: '2026-06-10',
                     note: null }] },
      { month: '2027-01', expected_idr: 240_000, expected_count: 1,
        received_idr: 0, received_count: 0,
        expected: [{ id: 2, ticker: 'DUMB', amount_idr: 240_000,
                     status: 'EXPECTED', cum_date: '2027-01-10',
                     pay_date: '2027-01-28', received_date: null,
                     note: null }],
        received: [] },
    ],
    projection: {
      status: 'ESTIMATE',
      basis: 'Announced EXPECTED dividends with a pay date in the '
        + 'next 12 months, spread over 12 months. Not received, '
        + 'not a promise.',
      next_12m_expected_idr: 240_000, announced_count: 1,
      monthly_idr: 20_000,
    },
  },
  holdings: { count: 1, groups: [{
    currency: 'IDR', priced_cost_basis: 1_000_000,
    priced_market_value: 1_200_000, growth: 200_000,
    growth_percent: 20, dividend_received: 50_000,
    priced_dividend_received: 50_000, total_return: 250_000,
    total_return_percent: 25, missing_dividend_count: 0,
    snapshot_date: '2026-12-23', unpriced_cost_basis: 0,
    missing_price_count: 0,
    items: [{ ticker: 'DUMA', market: 'IDX', currency: 'IDR',
              quantity: 1000, avg_cost: 1000, cost_basis: 1_000_000,
              last_price: 1200, price_date: '2026-12-23',
              market_value: 1_200_000, growth: 200_000,
              growth_percent: 20, dividend_received: 50_000,
              dividend_yield_on_cost_percent: 5,
              total_return: 250_000, total_return_percent: 25,
              allocation_percent: 100, source_note: 'dummy' }],
  }] },
}

describe('Journey calendar / next dividend / total return', () => {
  it('next-dividend card counts down, expected not received', () => {
    render(<DividendCard initData="x" dividend={base}
      isTest onChanged={() => {}} />)
    expect(screen.getByLabelText('Next dividend'))
      .toHaveTextContent('DUMB')
    expect(screen.getByText(/in 30 days/)).toBeInTheDocument()
    expect(screen.getAllByText(/Expected · not received/)
      .length).toBeGreaterThan(0)
  })

  it('calendar separates expected and received, basis stated', () => {
    render(<DividendCard initData="x" dividend={base}
      isTest onChanged={() => {}} />)
    expect(screen.getByText('Expected (announced)'))
      .toBeInTheDocument()
    expect(screen.getByText('Received (verified)'))
      .toBeInTheDocument()
    expect(screen.getByText(/Projection ESTIMATE/))
      .toBeInTheDocument()
    expect(screen.getByText(/without a cum\/pay date/))
      .toBeInTheDocument()
  })

  it('no estimate when projection has no announced basis', () => {
    const noEst: DividendSummary = { ...base, calendar: {
      ...base.calendar!,
      projection: { status: 'NO_ESTIMATE',
                    basis: 'No announced EXPECTED dividend with a '
                      + 'pay date in the next 12 months, so no '
                      + 'estimate is shown.',
                    next_12m_expected_idr: 0, announced_count: 0,
                    monthly_idr: null } } }
    render(<DividendCard initData="x" dividend={noEst}
      isTest onChanged={() => {}} />)
    expect(screen.getByText(/Projection: no estimate/))
      .toBeInTheDocument()
  })

  it('group total return + snapshot date after expanding', () => {
    render(<DividendCard initData="x" dividend={base}
      isTest onChanged={() => {}} />)
    fireEvent.click(screen.getByRole('button',
      { name: /Stocks bought/ }))
    expect(screen.getByText(/Total return incl\. received dividends/))
      .toBeInTheDocument()
    expect(screen.getByText(/Snapshot price date: 23 Dec 2026/))
      .toBeInTheDocument()
  })
})

describe('Stockbit PDF import (DEVTEST, confirm-only)', () => {
  it('hidden outside DEVTEST', () => {
    render(<DividendCard initData="x" dividend={base}
      isTest={false} onChanged={() => {}} />)
    expect(screen.queryByText(/Stockbit PDF import/))
      .not.toBeInTheDocument()
  })

  it('upload drafts only; confirm is a second explicit call',
    async () => {
      const draft = {
        rows: [{ trade_date: '2026-01-05', ticker: 'DUMA',
                 side: 'BUY', quantity_shares: 1000, price: 1000,
                 unit_assumed_shares: false,
                 duplicate_in_file: false, fingerprint: 'abc' }],
        positions: [{ ticker: 'DUMA', quantity_shares: 1000,
                      avg_cost: 1000, cost_basis: 1_000_000,
                      blocked: false, closed: false }],
        warnings: [], batch_fingerprint: 'abc',
        already_imported: false, writes_performed: false,
      }
      const fetchMock = vi.fn(async (url: string) => ({
        ok: true,
        json: async () => (String(url).includes('/draft')
          ? draft
          : { updated_tickers: ['DUMA'], skipped: [],
              warnings: [] }),
      }))
      vi.stubGlobal('fetch', fetchMock)
      const onChanged = vi.fn()
      render(<DividendCard initData="x" dividend={base}
        isTest onChanged={onChanged} />)
      const input = screen.getByLabelText(/Transaction-history PDF/)
      fireEvent.change(input, { target: { files: [
        new File(['%PDF-dummy'], 'dummy.pdf',
                 { type: 'application/pdf' })] } })
      await screen.findByText(/Will update on Confirm/)
      // Only the draft call so far; no confirm/write call.
      expect(fetchMock).toHaveBeenCalledTimes(1)
      expect(String(fetchMock.mock.calls[0][0]))
        .toContain('/stockbit-import/draft')
      expect(onChanged).not.toHaveBeenCalled()
      fireEvent.click(screen.getByRole('button',
        { name: 'Confirm import' }))
      await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
      expect(String(fetchMock.mock.calls[1][0]))
        .toContain('/stockbit-import/confirm')
      await waitFor(() => expect(onChanged).toHaveBeenCalled())
    })
})
