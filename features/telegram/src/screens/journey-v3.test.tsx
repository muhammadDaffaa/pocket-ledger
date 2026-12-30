import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import JourneyV3, {
  computeLadderV3, forecast, monthsToTarget, passiveLevel,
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
  it('ladder: modal x yield 5%, langkah + target', () => {
    const r = computeLadderV3(10_000_000, 5, 20_000_000)
    expect(r.map((x) => x.step))
      .toEqual([100_000, 1_000_000, 10_000_000, 20_000_000])
    expect(r[0].estAnnual).toBe(500_000)
    expect(r[1].progress).toBe(50)
    expect(r[1].shortfall).toBe(10_000_000)
  })
  it('passive level + kurang modal level berikutnya', () => {
    // 500rb/tahun = Rp1.370/hari: belum Permen (2rb/hari).
    const p = passiveLevel(500_000, 10_000_000, 5)
    expect(Math.round(p.perDay)).toBe(1_370)
    expect(p.reached).toBeNull()
    expect(p.next?.name).toBe('Permen')
    expect(Math.round(p.shortfallCapital)).toBe(4_600_000)
    const kopi = passiveLevel(15_000 * 365, 109_500_000, 5)
    expect(kopi.reached?.name).toBe('Kopi')
    expect(kopi.next?.name).toBe('Makan siang')
  })
  it('forecast compound: disetor vs hasil + dividen setahun', () => {
    const f = forecast(10_000_000, 1_000_000, 1, 8, 5)
    expect(f.deposited).toBe(22_000_000)
    expect(f.value).toBeGreaterThan(f.deposited)
    expect(f.dividendYear).toBeCloseTo(f.value * 0.05)
    const bear = forecast(10_000_000, 500_000, 5, -5, 3)
    expect(bear.dividendYear).toBeCloseTo(bear.value * 0.03)
  })
  it('monthsToTarget null tanpa target', () => {
    expect(monthsToTarget(10_000_000, 1_000_000, null)).toBeNull()
    expect(monthsToTarget(200_000_000, 0, 5_000_000)).toBe(0)
  })
})

describe('JourneyV3 screen', () => {
  it('urutan spec + label RECEIVED/EXPECTED/ESTIMATE terpisah', () => {
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={dividend} isTest
        investmentCapital={10_000_000}
        accounts={[{ name: 'RDN', subtype: 'investment',
          balance_as_of: 60_355, currency: 'IDR' }]}
        onChanged={() => {}} />
    </ToastProvider>)
    const heads = screen.getAllByRole('heading', { level: 3 })
      .map((h) => h.textContent)
    expect(heads.slice(0, 6)).toEqual([
      'Target dividen 2026', 'Passive income',
      'Dividen diterima 12 bulan', 'Kesehatan dividen',
      'Komposisi portofolio', 'Detail per saham',
    ])
    expect(screen.getByText(/Sisa menuju target/)).toBeInTheDocument()
    expect(screen.getByText(/per jam/)).toBeInTheDocument()
    expect(screen.getByText('Permen')).toBeInTheDocument()
    expect(screen.getByText('Makan siang')).toBeInTheDocument()
    // Bulan kosong = titik; 12 kolom bulan.
    expect(screen.getAllByRole('button', { name: /: diterima/ }))
      .toHaveLength(12)
    // Sumber terbesar 100% > 25% -> peringatan + simulasi -50%.
    expect(screen.getByText(/di atas 25%/)).toBeInTheDocument()
    expect(screen.getByText(/turun 50%/)).toBeInTheDocument()
    // Komposisi + US terpisah tanpa konversi diam-diam.
    expect(screen.getByText('Kas RDN')).toBeInTheDocument()
    expect(screen.getByText(/tidak dikonversi/)).toBeInTheDocument()
    // Detail saham: harga + sumber + waktu, jadwal belum ada data.
    expect(screen.getByText(/sumber: snapshot manual/))
      .toBeInTheDocument()
    expect(screen.getByText(/Jadwal dividen berikutnya belum ada data/))
      .toBeInTheDocument()
    // Kondisi porto di atas forecast, label bukan janji.
    expect(screen.getByText('Kondisi porto')).toBeInTheDocument()
    expect(screen.getByText(/Simulasi pasar turun 20%/))
      .toBeInTheDocument()
    expect(screen.getByText(/perkiraan, bukan janji/))
      .toBeInTheDocument()
    expect(screen.getByText('Bearish -5%')).toBeInTheDocument()
    expect(screen.getByText('Bullish +14%')).toBeInTheDocument()
    expect(screen.getByText(/Dividen pertama hanya/))
      .toBeInTheDocument()
  })

  it('catat dividen: draft -> tinjau -> Confirm', async () => {
    const { createDividend } = await import('../api')
    render(<ToastProvider>
      <JourneyV3 initData="x" dividend={dividend} isTest={false}
        investmentCapital={10_000_000} onChanged={() => {}} />
    </ToastProvider>)
    fireEvent.click(screen.getByRole('button',
      { name: /Catat dividen/ }))
    fireEvent.change(screen.getByLabelText(/Ticker/),
      { target: { value: 'dummy-a' } })
    fireEvent.change(screen.getByLabelText(/Nominal/),
      { target: { value: '250000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tinjau draft' }))
    expect(screen.getByText(/Confirm catatan dividen/))
      .toBeInTheDocument()
    expect(createDividend).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button',
      { name: 'Confirm simpan' }))
    expect(createDividend).toHaveBeenCalledWith('x',
      expect.objectContaining({ ticker: 'DUMMY-A',
        amount_idr: 250_000, status: 'EXPECTED' }))
  })

  it('tanpa harga terverifikasi: belum ada data, bukan angka', () => {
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
    expect(screen.getByText(/Harga pasar belum ada data/))
      .toBeInTheDocument()
    expect(screen.getByText(/Target tahunan belum diatur/))
      .toBeInTheDocument()
  })
})
