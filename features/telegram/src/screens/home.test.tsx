import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import HomeScreen from './Home'
import type { MiniAppSummary } from '../api'

// G4 Home: brand logos in account rows, next-due strip above the
// fold with tap-to-pay, honest safe-to-spend empty state.
afterEach(() => { cleanup(); sessionStorage.clear() })

const occ = {
  obligation_id: 1, name: 'XL Home', date: '2027-01-03', amount: 253690,
  paid_amount: 0, remaining_amount: 253690, payment_status: 'unpaid',
  status: 'upcoming', overdue: false, days_late: 0,
  category_id: null, account_id: null, pay_type: 'EXPENSE',
}

function fixture(over: Record<string, unknown> = {}) {
  return {
    environment: 'test', user: { first_name: 'Alex' },
    position: {
      available_balance: 100000, tracked_assets: 100000,
      tracked_liabilities: 50000, tracked_net_worth: 50000,
      asset_accounts: [
        { account_id: 1, name: 'BCA', subtype: 'SAVINGS', balance_as_of: 60000, currency: 'IDR' },
        { account_id: 2, name: 'KAS FISIK', subtype: 'CASH', balance_as_of: 40000, currency: 'IDR' },
      ],
      liability_accounts: [
        { account_id: 3, name: 'CC BCA', subtype: 'CREDIT_CARD', balance_as_of: 50000, currency: 'IDR' },
      ],
    },
    budget: null, budgets: [], budget_periods: [], goals: [],
    monthly: [], recent: [], reimbursement: null,
    setup: { complete: true, steps: [] },
    recurring: {
      period_start: '2026-12-25', period_end: '2027-01-24',
      today: '2026-12-28', total_period: 253690, total_remaining: 253690,
      remaining_count: 1, items: [], remaining_items: [],
      global_next_due: occ, overdue: [], days: [],
    },
    ...over,
  } as unknown as MiniAppSummary
}

function renderHome(data: MiniAppSummary, onPay = vi.fn()) {
  render(<HomeScreen data={data}
    liabilities={data.position.liability_accounts}
    initData="x" activeBudget={null}
    openCards={{ accounts: true, liabilities: true, monthly: false }}
    toggleCard={() => {}} safeOpen={false} setSafeOpen={() => {}}
    recurringAddSignal={0} recurringPrefill={null}
    allocationCard={null} goalsCard={null}
    onOpenReimburse={() => {}} onOpenBudgetTab={() => {}}
    onOpenBudgetSetup={() => {}} onOpenAccounts={() => {}}
    onOpenRecurring={() => {}} onRecurringDone={() => {}}
    onPayObligation={onPay} onAddTransaction={() => {}}
    onEditTransaction={() => {}} onAddOnDate={() => {}} />)
  return onPay
}

describe('G4 home', () => {
  it('hero, honest Left today empty state, no fake Rp0 daily', () => {
    renderHome(fixture())
    expect(screen.getByText(/Available/)).toBeInTheDocument()
    expect(screen.getByText(/Left today/)).toBeInTheDocument()
    expect(screen.getByText(/No active period/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Open Budget/ }))
      .toBeInTheDocument()
  })

  it('next-due strip shows brand + tap pays the obligation once', () => {
    const onPay = renderHome(fixture())
    const pays = screen.getAllByRole('button', { name: /Pay XL Home/ })
    const strip = pays.find((b) => /Next due/.test(b.textContent ?? ''))!
    expect(strip).toBeTruthy()
    // Strip + upcoming-list Pay (calendar revoked 28 Dec 2026);
    // XL still surfaces in the list.
    expect(pays).toHaveLength(2)
    expect(screen.getByText('Upcoming obligations')).toBeInTheDocument()
    fireEvent.click(strip)
    expect(onPay).toHaveBeenCalledTimes(1)
    expect(onPay.mock.calls[0][0].name).toBe('XL Home')
  })

  it('account + liability rows carry brand logos, custom falls back', () => {
    renderHome(fixture())
    // BCA account + CC BCA liability + XL next-due strip = 3 logo
    // imgs (decorative: alt empty, name text sits beside them).
    const imgs = [...document.querySelectorAll('img')]
    expect(imgs.length).toBeGreaterThanOrEqual(3)
    expect(imgs.every((i) => i.getAttribute('alt') === '')).toBe(true)
    // KAS FISIK has no brand: glyph chip, account name still text.
    expect(screen.getByText('KAS FISIK')).toBeInTheDocument()
    expect(document.querySelector('.pl-brand-fallback svg'))
      .not.toBeNull()
  })

  it('home own markup uses no tma- classes outside child cards', () => {
    renderHome(fixture({ recurring: undefined }))
    const hero = screen.getByText(/Available/).closest('section')
    expect(hero?.className).toContain('pl-home-hero')
    expect(document.querySelector('.pl-home-safe')).toBeTruthy()
    expect(document.querySelector('.tma-hero')).toBeNull()
    expect(document.querySelector('.tma-safe')).toBeNull()
  })
})
