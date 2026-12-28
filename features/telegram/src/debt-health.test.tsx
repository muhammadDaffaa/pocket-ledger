import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import DebtHealth, { CcUtilization, utilizationTone } from './DebtHealth'

describe('CcUtilization', () => {
  it('hidden when no limit set', () => {
    const { container } = render(<CcUtilization owed={2748354} limit={null} />)
    expect(container.textContent).toBe('')
  })

  it('shows 39,3% and remaining limit', () => {
    render(<CcUtilization owed={2748354} limit={7000000} />)
    expect(screen.getByText(/39,3% terpakai/)).toBeTruthy()
    expect(screen.getByText(/sisa limit Rp4\.251\.646 dari Rp7\.000\.000/)).toBeTruthy()
    expect(screen.getByText(/berdasarkan tercatat/)).toBeTruthy()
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
    expect(screen.getByText(/25,4% gaji/)).toBeTruthy()
    expect(screen.getByText(/8,6x/)).toBeTruthy()
    expect(screen.getByText(/estimasi minimum 10%/)).toBeTruthy()
    expect(screen.getByText(/reimburse istri Rp300\.000/)).toBeTruthy()
    expect(screen.getByText(/termasuk reimburse istri outstanding/))
      .toBeTruthy()
    expect(screen.getByText(/Threshold usulan/)).toBeTruthy()
  })

  it('hidden when no debt', () => {
    const { container } = render(<DebtHealth data={null} />)
    expect(container.textContent).toBe('')
  })
})
