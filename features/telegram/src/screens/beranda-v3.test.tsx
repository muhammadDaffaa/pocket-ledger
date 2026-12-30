import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { MiniAppSummary } from '../api'
import BerandaV3, { amanPerHari, collectDues, cycleWindow } from './beranda-v3'

// Dummy TEST figures only — never mockup/production numbers.
function summary(over: Partial<MiniAppSummary> = {}): MiniAppSummary {
  return {
    environment: 'test', user: { first_name: 'TEST' },
    position: {
      available_balance: 2_000_000, tracked_assets: 3_000_000,
      tracked_liabilities: 2_500_000, tracked_net_worth: 500_000,
      asset_accounts: [{ account_id: 1, name: 'Bank TEST',
        balance_as_of: 2_000_000, currency: 'IDR', active: true }],
      liability_accounts: [{ account_id: 2, name: 'CC TEST',
        subtype: 'CREDIT_CARD', balance_as_of: 2_500_000, active: true }],
    },
    budget: {
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 0, is_current: true },
      parents: [
        { id: 11, name: 'Core TEST', tx_type: 'EXPENSE', ceiling: 1_000_000,
          actual: 100_000, remaining: 900_000, utilization: 10 },
        { id: 12, name: 'Food TEST', tx_type: 'EXPENSE', ceiling: 0,
          actual: 50_000, remaining: 0, utilization: null },
        { id: 13, name: 'Alloc TEST', tx_type: 'ALLOCATION', ceiling: 0,
          actual: 0, remaining: 0, utilization: null },
      ],
    },
    budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
    goals: [], monthly: [],
    debt_health: { cc_owed: 2_500_000 } as MiniAppSummary['debt_health'],
    reimbursement: { label: 'TEST', amount: 0, claim_count: 0 },
    recurring: {
      period_start: '2026-12-25', period_end: '2027-01-24',
      today: '2026-12-30', total_period: 0, total_remaining: 0,
      remaining_count: 1, items: [], days: [],
      remaining_items: [{
        id: 7, name: 'Internet TEST', amount: 300_000, due_day: 10,
        category_id: null, category_name: null, next_due: '2027-01-10',
        occurrences: [{
          obligation_id: 7, name: 'Internet TEST', date: '2027-01-10',
          amount: 300_000, paid_amount: 0, remaining_amount: 300_000,
          payment_status: 'unpaid', status: 'upcoming', overdue: false,
          days_late: 0, category_id: null, account_id: null,
          pay_type: 'EXPENSE',
        }],
      }],
    },
    recent: [
      { id: 1, tx_type: 'BALANCE_CORRECTION', tx_date: '2026-12-30',
        description: 'Correction TEST', category_id: null,
        movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: 999 }] },
      { id: 2, tx_type: 'EXPENSE', tx_date: '2026-12-29',
        description: 'Shopping TEST', category_id: 11,
        movements: [{ account_id: 1, account: 'Bank TEST', balance_delta: -75_000 }] },
    ],
    ...over,
  }
}

const trend = (pts: number[]) => ({
  as_of: '2026-12-30', range: '30d' as const, accounts: [],
  selected_account: null, excluded_currencies: [],
  buckets: pts.map((available, i) => ({
    key: `d${i}`, label: `d${i}`, short_label: `d${i}`,
    period_start: '2026-12-01', period_end: '2026-12-30',
    snapshot_date: '2026-12-30', budget_period_id: null,
    is_partial: i === pts.length - 1, available,
    total_assets: available, debt: 0, account_balance: null,
    balance_corrections: 0,
  })),
})

function renderBeranda(data = summary(), pts = [1_000_000, 2_000_000]) {
  const props = {
    onPayObligation: vi.fn(), onOpenBudget: vi.fn(),
    onOpenReimburse: vi.fn(), onEditTransaction: vi.fn(),
  }
  render(<BerandaV3 data={data} initData="x" trend={trend(pts)} {...props} />)
  return props
}

afterEach(cleanup)

describe('cycle + safe per day', () => {
  it('payday cycle anchor 25, days left to cycle end', () => {
    expect(cycleWindow('2026-12-30', 25)).toEqual({
      start: '2026-12-25', end: '2027-01-24',
      payday: '2027-01-25', sisaHari: 25 })
    expect(cycleWindow('2027-01-24', 25).sisaHari).toBe(1)
    expect(cycleWindow('2027-01-10', 25).start).toBe('2026-12-25')
  })
  it('safe per day = (available - bills before payday) / days left', () => {
    expect(amanPerHari(2_000_000, 300_000, 25)).toBe(68_000)
    expect(amanPerHari(100_000, 300_000, 10)).toBe(-20_000)
  })
  it('collectDues dedupes and drops paid', () => {
    const data = summary()
    const occ = data.recurring!.remaining_items[0].occurrences[0]
    data.recurring!.global_next_due = occ
    expect(collectDues(data)).toHaveLength(1)
  })
})

describe('Home v3 render', () => {
  it('hero, safe per day after bills, card + budget attention, no old cards', () => {
    renderBeranda()
    expect(screen.getByText('Hello,')).toBeInTheDocument()
    expect(screen.getByText('TEST')).toBeInTheDocument()
    expect(screen.getByText('Available Balance')).toBeInTheDocument()
    // (2.000.000 - 300.000) / 25 = 68.000 -> Rp68k
    expect(screen.getByText(/Safe to spend today ±Rp68k/))
      .toBeInTheDocument()
    expect(screen.getByText(/25 days to payday/)).toBeInTheDocument()
    expect(screen.getByText('Cash Flow This Cycle')).toBeInTheDocument()
    expect(screen.getByText('Budget Progress')).toBeInTheDocument()
    expect(screen.getByText('Accounts')).toBeInTheDocument()
    expect(screen.getByText('Needs attention')).toBeInTheDocument()
    expect(screen.getByText('Card bill is higher than cash'))
      .toBeInTheDocument()
    expect(screen.getByText('Rp500.000')).toBeInTheDocument()
    expect(screen.getByText('1 of 2 categories have no budget'))
      .toBeInTheDocument()
    for (const gone of ['Liabilities', 'Monthly', 'Allocation',
      'Savings Goals', 'Setup', 'Upcoming', 'surplus']) {
      expect(screen.queryByText(new RegExp(gone, 'i'))).toBeNull()
    }
    // Budget % is budgeted-only (100k/1M = 10%), never the 142% bug.
    expect(screen.getByText('10% used')).toBeInTheDocument()
  })

  it('bills + recent without Correction; taps wired', () => {
    const props = renderBeranda()
    expect(screen.getByText('Bills due')).toBeInTheDocument()
    expect(screen.getByText('Recent transactions')).toBeInTheDocument()
    expect(screen.queryByText('Correction TEST')).toBeNull()
    expect(screen.getByText('−Rp75.000')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Pay Internet TEST/ }))
    expect(props.onPayObligation).toHaveBeenCalledOnce()
    fireEvent.click(screen.getByRole('button', { name: /Set up category budgets/ }))
    expect(props.onOpenBudget).toHaveBeenCalledOnce()
  })

  it('attention card hidden when empty; trend <2 = not enough data yet', () => {
    const data = summary({
      position: { ...summary().position, available_balance: 9_000_000 },
      debt_health: { cc_owed: 100_000 } as MiniAppSummary['debt_health'],
      budget: { ...summary().budget!,
        parents: summary().budget!.parents.map((b) => ({ ...b, ceiling: 1 })) },
      recurring: { ...summary().recurring!, remaining_items: [] },
    })
    renderBeranda(data, [9_000_000])
    expect(screen.queryByText('Needs attention')).toBeNull()
    expect(screen.getByText('Trend: not enough data yet')).toBeInTheDocument()
    expect(screen.queryByText('Bills due')).toBeNull()
  })

  it('info icon reveals formula, hidden by default', () => {
    renderBeranda()
    expect(screen.queryByText(/Safe per day =/)).toBeNull()
    fireEvent.click(screen.getByRole('button',
      { name: 'How safe per day is calculated' }))
    expect(screen.getByText(/Safe per day =/)).toBeInTheDocument()
  })
})

describe('Bills due status', () => {
  it('paid early cheaper is grey with savings + next due; unpaid shows early-pay window', () => {
    const data = summary()
    const base = data.recurring!.remaining_items[0].occurrences[0]
    data.recurring!.bill_statuses = [
      { ...base, obligation_id: 8, name: 'Paid Bill TEST',
        date: '2027-01-05', amount: 300_000, paid_amount: 253_690,
        actual_paid_amount: 253_690, savings_amount: 46_310,
        remaining_amount: 0, payment_status: 'paid',
        paid_date: '2026-12-30', paid_early_days: 6,
        next_due_date: '2027-02-05' },
      { ...base, date: '2027-01-03' },
    ]
    renderBeranda(data)
    expect(screen.getByText(/Paid early/)).toBeInTheDocument()
    expect(screen.getByText(/saved Rp46\.310 vs Rp300\.000/))
      .toBeInTheDocument()
    expect(screen.getByText(/next due 05 Feb 2027/)).toBeInTheDocument()
    expect(screen.getByText(/early-pay window open/)).toBeInTheDocument()
    // Paid row is not a pay button; unpaid row is.
    expect(screen.queryByRole('button',
      { name: /Pay Paid Bill TEST/ })).toBeNull()
    expect(screen.getByRole('button', { name: /Pay Internet TEST/ }))
      .toBeInTheDocument()
    expect(document.querySelector('.qw-bill-paid')).not.toBeNull()
  })
})
