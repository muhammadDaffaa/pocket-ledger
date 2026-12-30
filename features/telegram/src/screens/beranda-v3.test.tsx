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
        description: 'Belanja TEST', category_id: 11,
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

describe('cycle + aman per hari', () => {
  it('payday cycle anchor 25, sisa hari to cycle end', () => {
    expect(cycleWindow('2026-12-30', 25)).toEqual({
      start: '2026-12-25', end: '2027-01-24',
      payday: '2027-01-25', sisaHari: 25 })
    expect(cycleWindow('2027-01-24', 25).sisaHari).toBe(1)
    expect(cycleWindow('2027-01-10', 25).start).toBe('2026-12-25')
  })
  it('aman = (available - bills before payday) / sisa hari', () => {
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

describe('Beranda v3 render', () => {
  it('hero, aman setelah tagihan, perhatian CC + budget, no old cards', () => {
    renderBeranda()
    expect(screen.getByText('Halo, TEST')).toBeInTheDocument()
    expect(screen.getByText('Uang tersedia')).toBeInTheDocument()
    // (2.000.000 - 300.000) / 25 = 68.000 -> Rp68 rb
    expect(screen.getByText(/Aman per hari ±Rp68 rb · 25 hari ke gajian/))
      .toBeInTheDocument()
    expect(screen.getByText('Perlu perhatian')).toBeInTheDocument()
    expect(screen.getByText('Tagihan CC lebih besar dari kas'))
      .toBeInTheDocument()
    expect(screen.getByText('Rp500.000')).toBeInTheDocument()
    expect(screen.getByText('1 dari 2 kategori belum ada budget'))
      .toBeInTheDocument()
    for (const gone of ['Accounts', 'Liabilities', 'Monthly', 'Allocation',
      'Savings Goals', 'Setup', 'Upcoming', 'surplus']) {
      expect(screen.queryByText(new RegExp(gone, 'i'))).toBeNull()
    }
    // No wrong budget % on Beranda (142% bug stays Fase 3).
    expect(screen.queryByText(/%/)).toBeNull()
  })

  it('bills + recent without Correction; taps wired', () => {
    const props = renderBeranda()
    expect(screen.getByText('Tagihan jatuh tempo')).toBeInTheDocument()
    expect(screen.getByText('Transaksi terakhir')).toBeInTheDocument()
    expect(screen.queryByText('Correction TEST')).toBeNull()
    expect(screen.getByText('−Rp75.000')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Bayar Internet TEST/ }))
    expect(props.onPayObligation).toHaveBeenCalledOnce()
    fireEvent.click(screen.getByRole('button', { name: /Atur budget/ }))
    expect(props.onOpenBudget).toHaveBeenCalledOnce()
  })

  it('attention card hidden when empty; trend <2 = belum cukup data', () => {
    const data = summary({
      position: { ...summary().position, available_balance: 9_000_000 },
      debt_health: { cc_owed: 100_000 } as MiniAppSummary['debt_health'],
      budget: { ...summary().budget!,
        parents: summary().budget!.parents.map((b) => ({ ...b, ceiling: 1 })) },
      recurring: { ...summary().recurring!, remaining_items: [] },
    })
    renderBeranda(data, [9_000_000])
    expect(screen.queryByText('Perlu perhatian')).toBeNull()
    expect(screen.getByText('Tren: belum cukup data')).toBeInTheDocument()
    expect(screen.queryByText('Tagihan jatuh tempo')).toBeNull()
  })

  it('info icon reveals formula, hidden by default', () => {
    renderBeranda()
    expect(screen.queryByText(/Siklus 25 Des/)).toBeNull()
    fireEvent.click(screen.getByRole('button',
      { name: 'Cara hitung aman per hari' }))
    expect(screen.getByText(/Siklus 25 Des – 24 Jan/)).toBeInTheDocument()
  })
})
