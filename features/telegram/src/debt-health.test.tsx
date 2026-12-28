import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

afterEach(() => cleanup())
import DebtHealth, { CcUtilization, DebtComposition, debtColor, payoffEstimate, utilizationTone } from './DebtHealth'

describe('CcUtilization', () => {
  it('hidden when no limit set', () => {
    const { container } = render(<CcUtilization owed={2748354} limit={null} />)
    expect(container.textContent).toBe('')
  })

  it('shows 39,3% and remaining limit', () => {
    const { container } = render(<CcUtilization owed={2748354} limit={7000000} />)
    // Progress % on the right, footer split remaining | limit.
    expect(container.textContent).toMatch(/Credit limit used39,3%/)
    expect(container.textContent).toMatch(/Remaining Rp4\.251\.646/)
    expect(container.textContent).toMatch(/Limit Rp7\.000\.000/)
  })

  it('tones at 70/90 thresholds', () => {
    expect(utilizationTone(69.9)).toBe('ok')
    expect(utilizationTone(70)).toBe('warn')
    expect(utilizationTone(90)).toBe('bad')
  })
})

describe('DebtHealth', () => {
  it('shows DSR and multiple with labelled assumption', () => {
    render(<DebtHealth data={{
      cc_owed: 2748354, other_debt: 115560000, total_debt: 118608354,
      wife_reimburse_owed: 300000, wife_reimburse_claim_count: 1,
      monthly_income: 13726774, income_period: '25 Dec 2026 – 24 Jan 2027',
      income_is_current_cycle: true,
      fixed_debt_service: 3210000, cc_debt_service: 274835,
      cc_service_basis: 'estimate_10pct', monthly_debt_service: 3484835,
      debt_service_ratio_pct: 25.4, dsr_status: 'healthy',
      total_debt_income_multiple: 8.6, multiple_status: 'moderate',
    }} />)
    expect(screen.getByText(/25,4% of salary/)).toBeTruthy()
    expect(screen.getByText(/8,6×/)).toBeTruthy()
    expect(screen.getByText(/est\. minimum 10%/)).toBeTruthy()
    expect(document.body.textContent).toMatch(/Wife reimbursement Rp300\.000/)
    expect(screen.getByText(/wife reimbursement counts in the total/)).toBeTruthy()
    expect(screen.getByText(/Guide:/)).toBeTruthy()
    // DSR bar with the existing 30% healthy threshold marker.
    expect(screen.getByLabelText(/Debt service ratio 25,4% of salary, healthy/))
      .toBeTruthy()
    expect(document.body.textContent).toMatch(/30% healthy limit/)
  })

  it('hidden when no debt', () => {
    const { container } = render(<DebtHealth data={null} />)
    expect(container.textContent).toBe('')
  })
})

describe('DebtComposition', () => {
  it('stacked whole + remaining per liability, remaining only without basis', () => {
    const { container } = render(<DebtComposition items={[
      { account_id: 1, name: 'Car Debt', subtype: 'LOAN',
        owed: 115560000, share_pct: 97.7, credit_limit: null,
        utilization_pct: null, available_limit: null,
        recorded_principal: 115560000, paid_recorded: 0,
        remaining_pct: 100,
        installment: { amount: 3210000, due_day: 5,
          remaining_count: 36, window_total: null,
          next_due: '2027-01-05' } },
      { account_id: 2, name: 'CC BCA', subtype: 'CREDIT_CARD',
        owed: 2748354, share_pct: 2.3, credit_limit: 7000000,
        utilization_pct: 39.3, available_limit: 4251646,
        recorded_principal: null, paid_recorded: null,
        remaining_pct: null, installment: null },
      { account_id: null, name: 'Reimburse istri',
        subtype: 'WIFE_REIMBURSE', owed: 300000, share_pct: 0.3,
        credit_limit: null, utilization_pct: null,
        available_limit: null, recorded_principal: 500000,
        paid_recorded: 200000, remaining_pct: 60, installment: null },
    ]} />)
    expect(screen.getByLabelText(/Total debt composition, Rp118\.608\.354/)).toBeTruthy()
    expect(container.textContent).toMatch(/36 installments of/)
    expect(container.textContent).toMatch(/39,3% of limit used/)
    expect(container.textContent)
      .toMatch(/60,0% left of recorded starting Rp500\.000/)
  })

  it('hidden with no items', () => {
    const { container } = render(<DebtComposition items={[]} />)
    expect(container.textContent).toBe('')
  })
})

describe('debtColor', () => {
  it('distinct colour per debt type', () => {
    const base = { account_id: 1, name: 'x', owed: 1, share_pct: 1,
      credit_limit: null, utilization_pct: null, available_limit: null,
      recorded_principal: null, paid_recorded: null, remaining_pct: null,
      installment: null }
    const colors = ['LOAN', 'CREDIT_CARD', 'PERSONAL_DEBT', 'PAYLATER',
      'WIFE_REIMBURSE'].map((subtype, i) =>
      debtColor({ ...base, subtype }, i))
    expect(new Set(colors).size).toBe(5)
  })
})

describe('payoffEstimate', () => {
  it('derived from balance/installment, labelled, excludes interest', () => {
    const text = payoffEstimate({
      account_id: 1, name: 'Car', subtype: 'LOAN', owed: 115560000,
      share_pct: 97.7, credit_limit: null, utilization_pct: null,
      available_limit: null, recorded_principal: null,
      paid_recorded: null, remaining_pct: null,
      installment: { amount: 3210000, due_day: 5, remaining_count: 36,
        window_total: null, next_due: '2027-01-05' },
    })
    expect(text).toMatch(/^ESTIMATE · payoff ~Dec 2029/)
    expect(text).toMatch(/excludes interest\/fees — rate not recorded/)
  })
  it('null without a recorded installment (never invented)', () => {
    expect(payoffEstimate({
      account_id: 2, name: 'CC', subtype: 'CREDIT_CARD', owed: 100,
      share_pct: 1, credit_limit: 1000, utilization_pct: 10,
      available_limit: 900, recorded_principal: null,
      paid_recorded: null, remaining_pct: null, installment: null,
    })).toBeNull()
  })
})
