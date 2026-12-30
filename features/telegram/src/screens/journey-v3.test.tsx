import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import JourneyV3, {
  computeLadderV3, deriveInvestmentCapital, forecast,
  monthsToTarget, passiveLevel,
} from './journey-v3'
import { ToastProvider } from '../toast'
import type { DividendSummary } from '../api'

vi.mock('../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api')>()
  return { ...actual, createDividend: vi.fn(async () => ({})) }
})

const dividend: DividendSummary = {
  year: 2026, received_ytd_idr: 1_250_000,
  expected_total_idr: 420_000, target_idr: 5_000_000,
  target_percent: 25, estimate_monthly_idr: 139_167,
  estimate_inputs: { received_ytd_idr: 1_250_000,
    expected_total_idr: 420_000, months: 12 },
  yield_status: 'MISSING',
  next: [{ id: 7, ticker: 'DUMMY-A', amount_idr: 420_000,
    status: 'EXPECTED', cum_date: '2027-01-05',
    pay_date: '2027-01-20', received_date: null, note: null }],
  received_count: 2,
  journey: {
    total_received_idr: 1_250_000, received_count: 2, months_active: 2,
    monthly: [
      { month: '2026-06', amount_idr: 600_000, cumulative_idr: 600_000,
        segments: [{ ticker: 'DUMMY-C', amount_idr: 600_000 }] },
      { month: '2026-09', amount_idr: 650_000,
        cumulative_idr: 1_250_000,
        segments: [{ ticker: 'DUMMY-C', amount_idr: 650_000 }] },
    ],
    tickers: [{ ticker: 'DUMMY-C', total_idr: 1_250_000 }],
    first_received: { date: '2026-06-10', ticker: 'DUMMY-C',
      amount_idr: 600_000 },
    best_month: { month: '2026-09', amount_idr: 650_000 },
  },
  savings: { count: 3, totals: { IDR: 10_060_355, USD: 49.99 },
    items: [
      { name: 'RDN', label: 'Kas settlement', currency: 'IDR',
        balance: 60_355, is_reserved: false, description: null },
      { name: 'RDPU', label: 'Reksa dana pasar uang', currency: 'IDR',
        balance: 0, is_reserved: false, description: null },
      { name: 'Saham IDX', label: 'Modal tercatat', currency: 'IDR',
        balance: 10_000_000, is_reserved: true, description: null },
      { name: 'Saham US', label: 'Modal tercatat', currency: 'USD',
        balance: 49.99, is_reserved: true, description: null },
    ] },
  holdings: { count: 1, groups: [{
    currency: 'IDR', priced_cost_basis: 10_000_000,
    priced_market_value: 11_000_000, growth: 1_000_000,
    growth_percent: 10, dividend_received: 1_250_000,
    total_return: 2_250_000, total_return_percent: 22.5,
    missing_dividend_count: 0, missing_price_count: 0,
    snapshot_date: '2026-12-29',
    items: [{
      ticker: 'DUMMY-C', market: 'IDX', currency: 'IDR', quantity: 1000,
      avg_cost: 10_000, cost_basis: 10_000_000, last_price: 11_000,
      price_date: '2026-12-29', market_value: 11_000_000,
      growth: 1_000_000, growth_percent: 10,
      dividend_received: 1_250_000,
      dividend_yield_on_cost_percent: 12.5,
      total_return: 2_250_000, total_return_percent: 22.5,
      allocation_percent: 100, source_note: 'snapshot manual',
    }],
  }] },
}

afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('journey v3 logic', () => {
  it('ladder: capital x 5% yield, steps + target', () => {
    const r = computeLadderV3(10_000_000, 5, 20_000_000)
    expect(r.map((x) => x.step))
      .toEqual([100_000, 1_000_000, 10_000_000, 20_000_000])
    expect(r[0].estAnnual).toBe(500_000)
    expect(r[1].progress).toBe(50)
    expect(r[1].shortfall).toBe(10_000_000)
  })
  it('passive level + capital needed for next level', () => {
    // Rp500K/year = Rp1,370/day: not yet Candy (Rp2K/day).
    const p = passiveLevel(500_000, 10_000_000, 5)
    expect(Math.round(p.perDay)).toBe(1_370)
    expect(p.reached).toBeNull()
    expect(p.next?.name).toBe('Candy')
    expect(Math.round(p.shortfallCapital)).toBe(4_600_000)
    const kopi = passiveLevel(15_000 * 365, 109_500_000, 5)
    expect(kopi.reached?.name).toBe('Coffee')
    expect(kopi.next?.name).toBe('Lunch')
  })
  it('forecast compound: deposited vs gain + annual dividends', () => {
    const f = forecast(10_000_000, 1_000_000, 1, 8, 5)
    expect(f.deposited).toBe(22_000_000)
    expect(f.value).toBeGreaterThan(f.deposited)
    expect(f.dividendYear).toBeCloseTo(f.value * 0.05)
    const bear = forecast(10_000_000, 500_000, 5, -5, 3)
    expect(bear.dividendYear).toBeCloseTo(bear.value * 0.03)
  })
  it('monthsToTarget null without a target', () => {
    expect(monthsToTarget(10_000_000, 1_000_000, null)).toBeNull()
    expect(monthsToTarget(200_000_000, 0, 5_000_000)).toBe(0)
  })
  it('deriveInvestmentCapital: savings IDR excl. RDN settlement, '
    + 'incl. IDX + negative RDPU; USD ignored', () => {
    // Fixture: RDN settlement Rp60,355 excluded, RDPU Rp0,
    // IDX Rp10,000,000 included, USD item ignored -> Rp10,000,000
    // even when App's broken prop filter passes 0.
    expect(deriveInvestmentCapital(dividend, [], 0)).toBe(10_000_000)
    const negRdpu: DividendSummary = { ...dividend, savings: {
      count: 3, totals: { IDR: 9_900_000 },
      items: [
        { name: 'RDN', label: 'Settlement cash', currency: 'IDR',
          balance: 500_000, is_reserved: false, description: null },
        { name: 'RDPU', label: 'Money market fund', currency: 'IDR',
          balance: -100_000, is_reserved: false, description: null },
        { name: 'IDX stocks', label: 'Recorded capital',
          currency: 'IDR', balance: 10_000_000,
          is_reserved: true, description: null },
      ] } }
    expect(deriveInvestmentCapital(negRdpu, [], 0)).toBe(9_900_000)
  })
  it('deriveInvestmentCapital: accounts fallback (uppercase '
    + 'subtypes, IDR, active, excl. RDN), else prop', () => {
    const noSavings: DividendSummary = { ...dividend,
      savings: { count: 0, totals: {}, items: [] } }
    const accounts = [
      { name: 'IDX stocks', subtype: 'SAVINGS_FUND',
        balance_as_of: 8_000_000, currency: 'IDR', active: true },
      { name: 'RDPU', subtype: 'RDPU', balance_as_of: -50_000,
        currency: 'IDR', active: true },
      { name: 'RDN', subtype: 'BROKERAGE', balance_as_of: 900_000,
        currency: 'IDR', active: true },
      { name: 'US stocks', subtype: 'BROKERAGE',
        balance_as_of: 49_99, currency: 'USD', active: true },
      { name: 'Old fund', subtype: 'MUTUAL_FUND',
        balance_as_of: 700_000, currency: 'IDR', active: false },
      { name: 'Bank', subtype: 'BANK', balance_as_of: 5_000_000,
        currency: 'IDR', active: true },
    ]
    expect(deriveInvestmentCapital(noSavings, accounts, 0))
      .toBe(7_950_000)
    // Nothing derivable -> prop passes through unchanged.
    expect(deriveInvestmentCapital(noSavings, [], 123_000))
      .toBe(123_000)
  })
})

describe('JourneyV3 screen', () => {
  it('spec order + RECEIVED/EXPECTED/ESTIMATE labels separate', () => {
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={dividend} isTest
        investmentCapital={10_000_000}
        accounts={[{ name: 'RDN', subtype: 'investment',
          balance_as_of: 60_355, currency: 'IDR' }]}
        onChanged={() => {}} />
    </ToastProvider>)
    const heads = [...document.querySelectorAll('summary')]
      .map((h) => h.textContent?.replace('›', '').trim())
    expect(heads.slice(0, 6)).toEqual([
      'Annual dividend target', 'Estimated passive income',
      'Dividends received, 12 months', 'Dividend source health',
      'Portfolio composition', 'Per-stock detail',
    ])
    expect(screen.getByText(/Remaining to target/)).toBeInTheDocument()
    expect(screen.getByText(/per hour/)).toBeInTheDocument()
    expect(screen.getByText('Candy')).toBeInTheDocument()
    expect(screen.getByText('Parking')).toBeInTheDocument()
    expect(screen.getByText('Coffee')).toBeInTheDocument()
    expect(screen.getByText('Lunch')).toBeInTheDocument()
    // Empty month = dot; 12 month columns, English month labels.
    expect(screen.getAllByRole('button', { name: /: received/ }))
      .toHaveLength(12)
    expect(screen.getByRole('button', { name: /^May / }))
      .toBeInTheDocument()
    // Largest source 100% > 25% -> warning + -50% simulation.
    expect(screen.getByText(/over 25%/)).toBeInTheDocument()
    expect(screen.getByText(/fell 50%/)).toBeInTheDocument()
    // Composition + US separate, no silent conversion.
    expect(screen.getAllByText('RDN cash').length).toBeGreaterThan(0)
    expect(screen.getByText(/not converted/)).toBeInTheDocument()
    // Per-stock detail: price + source + date, no schedule data.
    expect(screen.getByText(/source: snapshot manual/))
      .toBeInTheDocument()
    expect(screen.getByText(/No next dividend schedule data yet/))
      .toBeInTheDocument()
    // Portfolio condition above forecast, not-a-promise label.
    expect(screen.getByText('Portfolio condition')).toBeInTheDocument()
    expect(screen.getByText('Investment capital')).toBeInTheDocument()
    expect(screen.getByText(/Simulation: market down 20%/))
      .toBeInTheDocument()
    expect(screen.getByText(/estimate, not a promise/))
      .toBeInTheDocument()
    expect(screen.getByText('Bearish -5%')).toBeInTheDocument()
    expect(screen.getByText('Moderate +8%')).toBeInTheDocument()
    expect(screen.getByText('Bullish +14%')).toBeInTheDocument()
    expect(screen.getByText('Growth forecast')).toBeInTheDocument()
    expect(screen.getAllByText(/5 years/).length)
      .toBeGreaterThan(0)
    expect(screen.getAllByText(/\/mo$/).length).toBeGreaterThan(0)
    expect(screen.getByText(/first dividend is counted only/))
      .toBeInTheDocument()
  })

  it('reference top: net worth hero, journey split + 12 bars, '
    + 'allocation donut Stocks/Mutual Funds/Others', () => {
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={dividend} isTest={false}
        investmentCapital={10_000_000}
        position={{ tracked_assets: 15_000_000,
          tracked_liabilities: 5_000_000,
          tracked_net_worth: 10_000_000 }}
        onChanged={() => {}} />
    </ToastProvider>)
    // Net Worth hero: assets | liabilities from API position.
    expect(screen.getByLabelText('Net worth')).toBeInTheDocument()
    expect(screen.getByText('Net Worth')).toBeInTheDocument()
    expect(screen.getByText('Assets')).toBeInTheDocument()
    expect(screen.getByText('Liabilities')).toBeInTheDocument()
    expect(screen.getByText('Rp15.000.000')).toBeInTheDocument()
    expect(screen.getAllByText('Rp5.000.000').length).toBeGreaterThan(0)
    // Journey card: Expected | Received split, 12 monthly bars.
    expect(screen.getByLabelText('Investment journey'))
      .toBeInTheDocument()
    expect(screen.getByText(/Dividends Received/)).toBeInTheDocument()
    expect(screen.getByText('Expected (EXPECTED)'))
      .toBeInTheDocument()
    expect(screen.getByText('Received (RECEIVED)'))
      .toBeInTheDocument()
    const bars = document.querySelectorAll('.j3-monthcol')
    expect(bars).toHaveLength(12)
    expect(bars[11].textContent).toContain('Sep')
    // Donut legend: fixture stocks Rp10M, RDPU Rp0, RDN Rp60,355.
    const alloc = screen.getByLabelText('Portfolio allocation')
    expect(alloc.textContent).toContain('Stocks')
    expect(alloc.textContent).toContain('Mutual Funds')
    expect(alloc.textContent).toContain('Others')
    expect(alloc.textContent).toContain('99%')
    expect(alloc.textContent).toContain('0%')
    // Collapse sections below are preserved, in order.
    const heads = [...document.querySelectorAll('summary')]
      .map((h) => h.textContent?.replace('›', '').trim())
    expect(heads[0]).toBe('Annual dividend target')
    expect(heads).toContain('Portfolio composition')
  })

  it('capital derived from savings when App prop is Rp0', () => {
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={dividend} isTest={false}
        investmentCapital={0} onChanged={() => {}} />
    </ToastProvider>)
    // IDX Rp10,000,000 (RDN settlement cash excluded), not Rp0.
    expect(screen.getAllByText('Rp10.000.000').length)
      .toBeGreaterThan(0)
    expect(screen.queryByText(/Investment capital Rp0\b/))
      .not.toBeInTheDocument()
  })

  it('record dividend: draft -> review -> Confirm', async () => {
    const { createDividend } = await import('../api')
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={dividend} isTest={false}
        investmentCapital={10_000_000} onChanged={() => {}} />
    </ToastProvider>)
    fireEvent.click(screen.getByRole('button',
      { name: /Record dividend/ }))
    fireEvent.change(screen.getByLabelText(/Ticker/),
      { target: { value: 'dummy-a' } })
    fireEvent.change(screen.getByLabelText(/Amount/),
      { target: { value: '250000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Review draft' }))
    expect(screen.getByText(/Confirm dividend record/))
      .toBeInTheDocument()
    expect(createDividend).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button',
      { name: 'Confirm and save' }))
    expect(createDividend).toHaveBeenCalledWith('x',
      expect.objectContaining({ ticker: 'DUMMY-A',
        amount_idr: 250_000, status: 'EXPECTED' }))
  })

  it('no verified price: no data yet, not a figure', () => {
    const noPrice: DividendSummary = {
      ...dividend, target_idr: null, target_percent: null,
      holdings: { count: 1, groups: [{
        currency: 'IDR', priced_cost_basis: 0, priced_market_value: 0,
        growth: 0, growth_percent: null, dividend_received: null,
        missing_price_count: 1, snapshot_date: null,
        items: [{
          ticker: 'DUMMY-C', market: 'IDX', currency: 'IDR',
          quantity: 1000, avg_cost: 10_000, cost_basis: 10_000_000,
          last_price: null, price_date: null, market_value: null,
          growth: null, growth_percent: null, dividend_received: null,
          dividend_yield_on_cost_percent: null, total_return: null,
          total_return_percent: null, allocation_percent: null,
          source_note: null,
        }],
      }] },
    }
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={noPrice} isTest={false}
        investmentCapital={10_000_000} onChanged={() => {}} />
    </ToastProvider>)
    expect(screen.getByText(/No verified market price data yet/))
      .toBeInTheDocument()
    expect(screen.getByText(/No annual target set yet/))
      .toBeInTheDocument()
  })
})
