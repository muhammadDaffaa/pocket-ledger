import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { MiniAppSummary } from '../api'
import { ToastProvider } from '../toast'
import DompetV3, { debtRows, groupAccounts } from './dompet-v3'

// Dummy TEST figures only — never mockup/production numbers.
function summary(): MiniAppSummary {
  return {
    environment: 'test', user: { first_name: 'TEST' },
    position: {
      available_balance: 1_500_000, tracked_assets: 4_500_000,
      tracked_liabilities: 5_000_000, tracked_net_worth: -500_000,
      asset_accounts: [
        { account_id: 1, name: 'Bank TEST', subtype: 'BANK',
          balance_as_of: 1_500_000, currency: 'IDR', active: true },
        { account_id: 2, name: 'Tabungan Terkunci TEST',
          subtype: 'SAVINGS', balance_as_of: 1_000_000,
          currency: 'IDR', reserved: true, active: true },
        { account_id: 3, name: 'RDPU TEST', subtype: 'RDPU',
          balance_as_of: 2_000_000, currency: 'IDR',
          reserved: true, active: true },
        { account_id: 4, name: 'Broker USD TEST', subtype: 'BROKERAGE',
          balance_as_of: 12_345, currency: 'USD', active: true },
        { account_id: 5, name: 'Nonaktif TEST', subtype: 'BANK',
          balance_as_of: 999_000, currency: 'IDR', active: false },
      ],
      liability_accounts: [
        { account_id: 9, name: 'Cicilan TEST', subtype: 'INSTALLMENT',
          balance_as_of: 5_000_000, active: true },
        { account_id: 10, name: 'Lunas TEST', subtype: 'LOAN',
          balance_as_of: 0, active: true },
      ],
    },
    budget: {
      period: { id: 1, start_date: '2026-12-25', end_date: '2027-01-24',
        overall_limit: 0, is_current: true },
      parents: [
        { id: 14, name: 'Alloc TEST', tx_type: 'ALLOCATION',
          ceiling: 2_000_000, actual: 1_000_000,
          allocation_actual: 1_000_000, remaining: 1_000_000,
          utilization: 50,
          children: [{ id: 15, name: 'Alloc Anak TEST',
            allocated: 1_000_000, actual: 500_000 }] },
      ],
    },
    budget_config: { cycle_type: 'PAYDAY', payday_anchor: 25 },
    goals: [{ id: 1, name: 'Education TEST',
      target_amount: 100_000_000, current_saved: 800_000 }],
    monthly: [],
    debt_health: {
      cc_owed: 0, other_debt: 5_000_000, total_debt: 5_000_000,
      debt_items: [
        { account_id: 9, name: 'Cicilan TEST', subtype: 'INSTALLMENT',
          owed: 5_000_000, share_pct: 100, credit_limit: null,
          utilization_pct: null, available_limit: null,
          recorded_principal: 6_000_000, paid_recorded: 1_000_000,
          remaining_pct: 83,
          installment: { amount: 200_000, due_day: 5,
            remaining_count: 25, total_count: 48, paid_count: 13,
            window_total: 9_600_000, next_due: '2027-02-05' } },
        { account_id: 10, name: 'Lunas TEST', subtype: 'LOAN',
          owed: 0, share_pct: 0, credit_limit: null,
          utilization_pct: null, available_limit: null,
          recorded_principal: null, paid_recorded: null,
          remaining_pct: 0, installment: null },
      ],
      wife_reimburse_owed: 0, wife_reimburse_claim_count: 0,
      monthly_income: 10_000_000, income_period: 'cycle',
      income_is_current_cycle: true, fixed_debt_service: 200_000,
      cc_debt_service: 0, cc_service_basis: 'test',
      monthly_debt_service: 200_000, debt_service_ratio_pct: 25,
      dsr_status: null, total_debt_income_multiple: null,
      multiple_status: null,
    },
    recent: [],
  }
}

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
})

describe('Accounts (gear) Quiet Wealth', () => {
  it('groupAccounts: usable/locked/investment, USD separate, inactive out', () => {
    const groups = groupAccounts(summary().position.asset_accounts)
    expect(groups.map((g) => [g.id, g.total])).toEqual([
      ['usable', 1_500_000],
      ['locked', 1_000_000],
      ['investment', 2_000_000],
      ['usd', 12_345],
    ])
  })

  it('debtRows: zero remaining hidden, liability fallback works', () => {
    const rows = debtRows(summary())
    expect(rows).toHaveLength(1)
    expect(rows[0].name).toBe('Cicilan TEST')
    expect(rows[0].owed).toBe(5_000_000)

    const noHealth = summary()
    noHealth.debt_health = null
    const fallback = debtRows(noHealth)
    expect(fallback.map((r) => r.name)).toEqual(['Cicilan TEST'])
  })

  it('renders debt/accounts/goals/allocation, zero debt and inactive hidden', () => {
    render(<ToastProvider><DompetV3 data={summary()} initData="x"
      onDone={() => {}} /></ToastProvider>)
    expect(screen.getByRole('heading', { name: 'Accounts' }))
      .toBeInTheDocument()
    expect(screen.getByText('Cicilan TEST')).toBeInTheDocument()
    expect(screen.getByText(/13 of 48 installments/)).toBeInTheDocument()
    expect(screen.queryByText('Lunas TEST')).not.toBeInTheDocument()
    expect(screen.getByText('Usable')).toBeInTheDocument()
    expect(screen.getByText('Locked')).toBeInTheDocument()
    expect(screen.getByText('Investment')).toBeInTheDocument()
    expect(screen.getByText('USD (separate)')).toBeInTheDocument()
    expect(screen.getAllByText('$123.45')).toHaveLength(2)
    expect(screen.queryByText('Nonaktif TEST')).not.toBeInTheDocument()
    expect(screen.getByText('Education TEST')).toBeInTheDocument()
    expect(screen.getByText('0.8%')).toBeInTheDocument()
    expect(screen.getByText('Alloc TEST')).toBeInTheDocument()
    expect(screen.getByText('Alloc Anak TEST')).toBeInTheDocument()
    // Journey entry absent until App wires onOpenJourney.
    expect(screen.queryByRole('button', { name: /Perjalanan/ }))
      .not.toBeInTheDocument()
  })

  it('collapse open/close per section', () => {
    render(<ToastProvider><DompetV3 data={summary()} initData="x"
      onDone={() => {}} /></ToastProvider>)
    const head = screen.getByRole('button', { name: /^Accounts/ })
    expect(head).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(head)
    expect(head).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('Bank TEST')).not.toBeInTheDocument()
    fireEvent.click(head)
    expect(screen.getByText('Bank TEST')).toBeInTheDocument()
  })

  it('Perjalanan button calls onOpenJourney when wired', () => {
    const onOpenJourney = vi.fn()
    render(<ToastProvider><DompetV3 data={summary()} initData="x"
      onDone={() => {}} onOpenJourney={onOpenJourney} /></ToastProvider>)
    fireEvent.click(screen.getByRole('button', { name: /Perjalanan/ }))
    expect(onOpenJourney).toHaveBeenCalledTimes(1)
  })

  it('Settings opens existing Settings subview, back returns', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ categories: [], budget_period_id: 1,
        writes_enabled: true }),
      { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider><DompetV3 data={summary()} initData="x"
      onDone={() => {}} /></ToastProvider>)
    fireEvent.click(screen.getByRole('button', { name: /Settings/ }))
    expect(await screen.findByRole('heading', { name: 'Settings' }))
      .toBeInTheDocument()
    // Existing Settings CRUD preserved inside the subview.
    expect(await screen.findByRole('button', { name: /My Accounts/ }))
      .toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: /Back to Accounts/ }))
    expect(screen.getByRole('heading', { name: 'Accounts' }))
      .toBeInTheDocument()
  })
})
