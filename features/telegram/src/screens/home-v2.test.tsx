import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import HomeV2Top, { daysToPayday } from './home-v2'
import type { AccountTrend, MiniAppSummary } from '../api'

afterEach(cleanup)

const trend = {
  buckets: [
    { available: 100000 }, { available: 120000 }, { available: 90000 },
  ],
} as unknown as AccountTrend

function fixture(over: Record<string, unknown> = {}) {
  return {
    user: { first_name: 'Alex' },
    position: {
      available_balance: -5000, tracked_assets: 100000,
      tracked_liabilities: 200000, tracked_net_worth: -100000,
      asset_accounts: [
        { account_id: 1, name: 'BCA', balance_as_of: 100000, currency: 'IDR' },
        { account_id: 2, name: 'US', balance_as_of: 0, currency: 'USD' },
      ],
      liability_accounts: [
        { account_id: 3, name: 'CC', subtype: 'CREDIT_CARD',
          balance_as_of: 200000, utilization_pct: 40 },
      ],
    },
    debt_health: { debt_service_ratio_pct: 25, debt_items: [] },
    recurring: {
      today: '2026-12-29', period_end: '2027-01-24',
      overdue: [{
        obligation_id: 1, name: 'XL Home', date: '2026-12-28',
        remaining_amount: 253690, payment_status: 'unpaid',
        overdue: true, days_late: 1,
      }],
      remaining_items: [],
    },
    recent: [{
      id: 9, tx_type: 'EXPENSE', tx_date: '2026-12-29',
      description: 'Coffee', movements: [{ account_id: 1, account: 'BCA', balance_delta: -34000 }],
    }],
    ...over,
  } as unknown as MiniAppSummary
}

describe('home v2 top', () => {
  it('days to payday = period end minus today', () => {
    expect(daysToPayday('2027-01-24', '2026-12-29')).toBe(26)
    expect(daysToPayday(null, '2026-12-29')).toBeNull()
  })

  it('hero, trend, rings, overdue due, last tx; minus labelled', () => {
    const onPay = vi.fn()
    render(<HomeV2Top data={fixture()} activeBudget={null} initData="x"
      trend={trend} onPayObligation={onPay} onOpenAccounts={() => {}} />)
    expect(screen.getByText(/26 days/)).toBeInTheDocument()
    expect(screen.getByText(/debt is higher than assets/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Card limit: 40 percent/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Installments: 25 percent/)).toBeInTheDocument()
    expect(screen.getByText(/Budget used/)).toBeInTheDocument()
    expect(screen.getByText(/Overdue 1d/)).toBeInTheDocument()
    expect(screen.getByText('Coffee')).toBeInTheDocument()
    expect(screen.queryByText(/est\./)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Pay XL Home/ }))
    expect(onPay).toHaveBeenCalledTimes(1)
  })

  it('empty states honest, no invented numbers', () => {
    const empty = fixture({
      recurring: { today: '2026-12-29', period_end: null, overdue: [], remaining_items: [] },
      recent: [], debt_health: null,
    })
    render(<HomeV2Top data={empty} activeBudget={null} initData="x"
      trend={null} onPayObligation={() => {}} onOpenAccounts={() => {}} />)
    expect(screen.getByText('Nothing due')).toBeInTheDocument()
    expect(screen.getByText('No transactions yet')).toBeInTheDocument()
    expect(screen.getByText(/Not enough data/)).toBeInTheDocument()
    expect(screen.getByText(/Payday period not set/)).toBeInTheDocument()
  })
})
