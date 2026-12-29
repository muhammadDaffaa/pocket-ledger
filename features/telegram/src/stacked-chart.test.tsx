import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import DividendCard from './DividendCard'
import type { DividendSummary } from './api'
import Insights from './screens/Insights'
import type { MiniAppSummary } from './api'
import {
  groupTopSegments, HorizontalStack, StackedMonthlyBars,
} from './StackedChart'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('groupTopSegments', () => {
  it('top 5 + Other preserves the exact total', () => {
    const input = [60, 50, 40, 30, 20, 10, 5].map((amount, i) => ({
      name: `Cat ${i}`, amount,
    }))
    const out = groupTopSegments(input)
    expect(out.map((s) => s.name)).toEqual(
      ['Cat 0', 'Cat 1', 'Cat 2', 'Cat 3', 'Cat 4', 'Other'])
    expect(out.reduce((a, s) => a + s.amount, 0)).toBe(215)
    expect(out[5].amount).toBe(15)
  })

  it('a real "Other" merges into the synthetic Other', () => {
    const out = groupTopSegments([
      { name: 'Other', amount: 100 }, { name: 'A', amount: 50 },
    ])
    expect(out.map((s) => s.name)).toEqual(['A', 'Other'])
    expect(out[1].amount).toBe(100)
  })
})

describe('StackedMonthlyBars', () => {
  it('tap a month selects it; labels carry exact values', () => {
    const onSelect = vi.fn()
    render(<StackedMonthlyBars selected={null} onSelect={onSelect}
      ariaLabel="Monthly test chart"
      months={[
        { key: '2026-11', label: 'Nov 2026', shortLabel: 'Nov',
          total: 300, segments: [
            { name: 'Living', amount: 200, color: 'red' },
            { name: 'Fun', amount: 100, color: 'blue' }] },
        { key: '2026-12', label: 'Dec 2026', shortLabel: 'Dec',
          total: 0, isPartial: true, segments: [] },
      ]} />)
    fireEvent.click(screen.getByRole('button',
      { name: /Nov 2026: total Rp300\. Living Rp200, Fun Rp100/ }))
    expect(onSelect).toHaveBeenCalledWith(0)
    expect(screen.getByRole('button',
      { name: /Dec 2026 \(so far\): total Rp0/ })).toBeInTheDocument()
  })

  it('horizontal stack hides when total is zero', () => {
    const { container } = render(<HorizontalStack ariaLabel="x"
      segments={[{ name: 'A', amount: 0, color: 'red' }]} />)
    expect(container.textContent).toBe('')
  })
})

const dividend: DividendSummary = {
  year: 2026, received_ytd_idr: 900_000, expected_total_idr: 0,
  target_idr: null, target_percent: null, estimate_monthly_idr: 75_000,
  estimate_inputs: { received_ytd_idr: 900_000,
                     expected_total_idr: 0, months: 12 },
  yield_status: 'MISSING', next: [], received_count: 3,
  holdings: { count: 0, groups: [] },
  journey: {
    total_received_idr: 900_000, received_count: 3, months_active: 2,
    monthly: [
      { month: '2026-11', amount_idr: 500_000,
        cumulative_idr: 500_000,
        segments: [{ ticker: 'AAA', amount_idr: 300_000 },
                   { ticker: 'BBB', amount_idr: 200_000 }] },
      { month: '2026-12', amount_idr: 400_000,
        cumulative_idr: 900_000,
        segments: [{ ticker: 'AAA', amount_idr: 400_000 }] },
    ],
    tickers: [{ ticker: 'AAA', total_idr: 700_000 },
              { ticker: 'BBB', total_idr: 200_000 }],
    first_received: { date: '2026-11-10', ticker: 'AAA',
                      amount_idr: 300_000 },
    best_month: { month: '2026-11', amount_idr: 500_000 },
  },
}

describe('Journey stacked by ticker', () => {
  it('legend, tap tooltip with cumulative, YoC MISSING', () => {
    render(<DividendCard initData="x" dividend={dividend}
      isTest onChanged={() => {}} />)
    expect(screen.getByText(/Yield on cost/)).toBeInTheDocument()
    expect(screen.getAllByText('MISSING').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button',
      { name: /Nov 26: total Rp500\.000/ }))
    expect(document.body.textContent)
      .toMatch(/AAA Rp300\.000 · BBB Rp200\.000 · cumulative Rp500\.000/)
    expect(screen.getByText(/Data table — monthly received by ticker/))
      .toBeInTheDocument()
  })
})

describe('Insights expense-by-category card', () => {
  it('renders stacked months, legend, summary; tap shows values',
    async () => {
      const payload = {
        as_of: '2026-12-28', mode: 'cycle', months: 12, cycles: 6,
        bucket_count: 2, active_buckets: 2,
        avg_per_active_bucket: 500_000, total: 1_000_000,
        categories: [
          { category_id: 1, name: 'Living', total: 700_000 },
          { category_id: null, name: 'Other', total: 300_000 },
        ],
        buckets: [
          { key: 'cycle-2', month: 'cycle-2',
            label: '25 Oct 2026 \u2013 24 Nov 2026',
            short_label: '25 Oct', budget_period_id: 2,
            period_start: '2026-10-25', period_end: '2026-11-24',
            is_partial: false,
            total: 600_000,
            segments: [
              { category_id: 1, name: 'Living', amount: 400_000 },
              { category_id: null, name: 'Other', amount: 200_000 }] },
          { key: 'cycle-1', month: 'cycle-1',
            label: '25 Nov 2026 \u2013 24 Dec 2026',
            short_label: '25 Nov', budget_period_id: 1,
            period_start: '2026-11-25', period_end: '2026-12-24',
            is_partial: true,
            total: 400_000,
            segments: [
              { category_id: 1, name: 'Living', amount: 300_000 },
              { category_id: null, name: 'Other', amount: 100_000 }] },
        ],
      }
      vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
        ok: true,
        json: async () => (String(url).includes('expense-by-category')
          ? payload : {}),
      })))
      const summary = {
        environment: 'test', user: { first_name: 'Alex' },
        position: { available_balance: 0, tracked_assets: 0,
          tracked_liabilities: 0, tracked_net_worth: 0,
          asset_accounts: [], liability_accounts: [] },
        budget: null, budgets: [], budget_config: null, goals: [],
        monthly: [{ label: 'Dec 2026', income: 0, expense: 0,
                    surplus: 0, is_partial: true }],
        recent: [],
      } as unknown as MiniAppSummary
      render(<Insights data={summary} initData="x"
        activeBudget={null} onBack={() => {}} />)
      expect(await screen.findByText('Expense by category'))
        .toBeInTheDocument()
      const nov = await screen.findByRole('button',
        { name: /25 Oct 2026.*total Rp600\.000/ })
      fireEvent.click(nov)
      expect(document.body.textContent)
        .toMatch(/Living Rp400\.000 · Other Rp200\.000/)
      expect(screen.getByText(/Data table — expense by category by cycle/))
        .toBeInTheDocument()
    })
})
