import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { ToastProvider } from './toast'
import type { DividendSummary, MiniAppSummary } from './api'

const dividend: DividendSummary = {
  year: 2026,
  received_ytd_idr: 1_250_000,
  expected_total_idr: 420_000,
  target_idr: 5_000_000,
  target_percent: 25,
  estimate_monthly_idr: 139_167,
  estimate_inputs: { received_ytd_idr: 1_250_000,
                     expected_total_idr: 420_000, months: 12 },
  yield_status: 'MISSING',
  next: [],
  received_count: 2,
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
  savings: { count: 2, totals: { IDR: 210_000, USD: 49.99 },
    items: [
      { name: 'RDN', label: 'Settlement broker (cash)',
        currency: 'IDR', balance: 60_355, is_reserved: false,
        description: null },
      { name: 'Anak\u2019s Saving US',
        label: 'Saham US \u00b7 modal tercatat',
        currency: 'USD', balance: 49.99, is_reserved: true,
        description: null },
    ] },
  holdings: { groups: [], count: 0 },
}

function summary(withDividend: boolean): MiniAppSummary {
  return {
    environment: withDividend ? 'test' : 'production',
    user: { first_name: 'Alex' },
    position: {
      available_balance: 0, tracked_assets: 0,
      tracked_liabilities: 0, tracked_net_worth: 0,
      asset_accounts: [], liability_accounts: [],
    },
    budget: null, budget_config: null,
    goals: [], monthly: [], recent: [],
    dividend: withDividend ? dividend : null,
  }
}

const getSummary = vi.fn()
vi.mock('./api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api')>()
  return { ...actual,
           getMiniAppSummary: (...a: unknown[]) => getSummary(...a) }
})

beforeEach(() => {
  window.Telegram = { WebApp: {
    colorScheme: 'light', themeParams: {}, initData: 'test-init',
    ready: () => {}, expand: () => {},
  } }
})
afterEach(() => {
  cleanup(); vi.clearAllMocks(); sessionStorage.clear()
  delete window.Telegram
})

describe('Pocket Ledger switch = Journey page (DEVTEST)', () => {
  it('title click swaps Ledger <-> Dividend page', async () => {
    getSummary.mockResolvedValue(summary(true))
    render(<ToastProvider><App /></ToastProvider>)

    const title = await screen.findByRole('button',
      { name: 'Open Journey page' })
    // Explicit switch visible; Ledger active first.
    expect(screen.getByRole('button', { name: /💰 Ledger/ }))
      .toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: /🌱 Journey/ }))
      .toHaveAttribute('aria-pressed', 'false')
    // Ledger page first; dividend card no longer in home scroll.
    expect(screen.getByText(/Available money/)).toBeInTheDocument()
    expect(screen.queryByText(/Received so far this year/)).not.toBeInTheDocument()

    // Tap title -> Dividend page only.
    fireEvent.click(title)
    expect(await screen.findByText(/2026 dividend target/))
      .toBeInTheDocument()
    expect(screen.queryByText(/Available money/)).not.toBeInTheDocument()
    expect(screen.getByRole('button',
      { name: 'Back to Pocket Ledger page' }))
      .toHaveAttribute('aria-pressed', 'true')

    // Back button -> Ledger page.
    fireEvent.click(screen.getByRole('button',
      { name: /⬅️ Pocket Ledger/ }))
    expect(await screen.findByText(/Available money/)).toBeInTheDocument()
    expect(screen.queryByText(/Received so far this year/)).not.toBeInTheDocument()

    // Title again -> Dividend; bottom Home tab -> back to Ledger.
    fireEvent.click(screen.getByRole('button',
      { name: 'Open Journey page' }))
    expect(await screen.findByText(/2026 dividend target/))
      .toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Home/ }))
    expect(await screen.findByText(/Available money/)).toBeInTheDocument()
    expect(screen.queryByText(/Received so far this year/)).not.toBeInTheDocument()

    // Switch button -> Journey screen.
    fireEvent.click(screen.getByRole('button',
      { name: /🌱 Journey/ }))
    expect(await screen.findByText(/Dividends received \(12 months\)/))
      .toBeInTheDocument()
    expect(screen.getByText(/first dividend is counted only/)).toBeInTheDocument()
    // Journey v2 (Fase 5B): batang 12 bulan RECEIVED, bulan
    // kosong titik; label RECEIVED/EXPECTED/ESTIMATE terpisah.
    expect(screen.getByRole('button',
      { name: /Jun 2026: received Rp600\.000/ })).toBeInTheDocument()
    expect(screen.getByText(/Passive income/)).toBeInTheDocument()
    expect(screen.getByText(/Remaining to target/)).toBeInTheDocument()
    expect(screen.getByText(/Portfolio composition/)).toBeInTheDocument()
    expect(screen.getByText('RDN cash')).toBeInTheDocument()
    expect(screen.getByText(/not converted/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /🌱 Journey/ }))
      .toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByRole('button',
      { name: /💰 Ledger/ }))
    expect(await screen.findByText(/Available money/)).toBeInTheDocument()
  })

  it('no dividend data (Production): title stays plain, no page', async () => {
    getSummary.mockResolvedValue(summary(false))
    render(<ToastProvider><App /></ToastProvider>)
    expect(await screen.findByText(/Available money/)).toBeInTheDocument()
    expect(screen.getByText('💰 Pocket Ledger')).toBeInTheDocument()
    expect(screen.queryByRole('button',
      { name: 'Open Journey page' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button',
      { name: /🌱 Journey/ })).not.toBeInTheDocument()
    expect(screen.queryByText(/Received so far this year/)).not.toBeInTheDocument()
  })
})
