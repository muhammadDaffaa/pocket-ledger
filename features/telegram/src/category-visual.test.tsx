import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import {
  CategoryChip, DONUT_COLORS, FlowBars, categoryVisual,
} from './category-visual'
import { cycleWeeks } from './screens/beranda-v3'

afterEach(cleanup)

describe('Quiet Wealth colorful category visuals', () => {
  it('maps reference categories to distinct icon + colour', () => {
    expect(categoryVisual('Food & Beverages').icon).toBe('utensils')
    expect(categoryVisual('Transport').icon).toBe('car')
    expect(categoryVisual('Baby Needs').icon).toBe('baby')
    expect(categoryVisual('Core Living').icon).toBe('home')
    expect(categoryVisual('Financial Allocation').icon)
      .toBe('trending')
    expect(categoryVisual('Salary').icon).toBe('coins')
    expect(categoryVisual('Groceries TEST').icon).toBe('cart')
    const hues = new Set(['Food', 'Transport', 'Baby Needs',
      'Health', 'Bills', 'Education', 'Shopping']
      .map((n) => categoryVisual(n).fg))
    expect(hues.size).toBe(7)
  })
  it('hash fallback is deterministic', () => {
    expect(categoryVisual('Zebra TEST'))
      .toEqual(categoryVisual('Zebra TEST'))
  })
  it('chip renders decorative icon disc', () => {
    const { container } = render(<CategoryChip name="Transport" />)
    const chip = container.querySelector('.qw-cat-chip')
    expect(chip).not.toBeNull()
    expect(chip?.getAttribute('data-cat-icon')).toBe('car')
    expect(chip?.getAttribute('aria-hidden')).toBe('true')
  })
  it('donut palette is pine/jade/amber/terracotta/blue-grey+', () => {
    expect(DONUT_COLORS.slice(0, 5)).toEqual(
      ['#183B32', '#7FB69E', '#D9A05B', '#C96F4A', '#5B7A8C'])
  })
  it('flow bars pair jade in / amber out per week', () => {
    const { container } = render(<FlowBars incomeLabel="Income"
      expenseLabel="Expense" buckets={[
        { label: 'W1', income: 100, expense: 40 },
        { label: 'W2', income: 50, expense: 80 }]} />)
    expect(container.querySelectorAll('.qw-bar-in')).toHaveLength(2)
    expect(container.querySelectorAll('.qw-bar-out')).toHaveLength(2)
  })
  it('weekly tooltip: tap/hover/focus shows range + exact amounts', () => {
    render(<FlowBars incomeLabel="Income" expenseLabel="Expense"
      buckets={[
        { label: 'W1', income: 11111111, expense: 123456,
          detail: '25 Dec 2026 – 31 Dec 2026' },
        { label: 'W2', income: 0, expense: 5000,
          detail: '01 Jan 2027 – 07 Jan 2027' }]} />)
    const w1 = screen.getByRole('button', {
      name: /W1, 25 Dec 2026 – 31 Dec 2026: Income Rp11\.111\.111, Expense Rp123\.456/ })
    // tap (click) opens, second tap closes
    fireEvent.click(w1)
    let tip = screen.getByRole('tooltip')
    expect(tip).toHaveTextContent('W1 · 25 Dec 2026 – 31 Dec 2026')
    expect(tip).toHaveTextContent('IncomeRp11.111.111')
    expect(tip).toHaveTextContent('ExpenseRp123.456')
    expect(w1).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(w1)
    expect(screen.queryByRole('tooltip')).toBeNull()
    // keyboard focus opens, Escape closes
    fireEvent.focus(w1)
    expect(screen.getByRole('tooltip')).toBeInTheDocument()
    fireEvent.keyDown(w1, { key: 'Escape' })
    expect(screen.queryByRole('tooltip')).toBeNull()
    // mouse hover opens the other week, leave closes
    const w2 = screen.getByRole('button', { name: /^W2,/ })
    fireEvent.pointerEnter(w2, { pointerType: 'mouse' })
    tip = screen.getByRole('tooltip')
    expect(tip).toHaveTextContent('W2 · 01 Jan 2027 – 07 Jan 2027')
    expect(tip).toHaveTextContent('ExpenseRp5.000')
    fireEvent.pointerLeave(w2, { pointerType: 'mouse' })
    expect(screen.queryByRole('tooltip')).toBeNull()
  })
  it('cycleWeeks groups real daily buckets by cycle week', () => {
    const b = (d: string, income: number, expense: number) => ({
      label: d, period_start: d, income, expense,
      net: income - expense })
    expect(cycleWeeks([
      b('2026-12-20', 999, 999), // before cycle: excluded
      b('2026-12-25', 100, 10), b('2026-12-31', 0, 5),
      b('2027-01-01', 0, 7), b('2027-01-20', 50, 0),
    ], '2026-12-25')).toEqual([
      { label: 'W1', income: 100, expense: 15,
        detail: '25 Dec 2026 – 31 Dec 2026' },
      { label: 'W2', income: 0, expense: 7,
        detail: '01 Jan 2027 – 07 Jan 2027' },
      { label: 'W3', income: 0, expense: 0,
        detail: '08 Jan 2027 – 14 Jan 2027' },
      { label: 'W4', income: 50, expense: 0,
        detail: '15 Jan 2027 – 21 Jan 2027' },
    ])
    expect(cycleWeeks([], '2026-12-25')).toEqual([])
    // W1-W4 only: ghost weeks pad to W4, whose exact range folds
    // days 29+ in and runs to the cycle end; amounts stay zero
    const padded = cycleWeeks([b('2026-12-25', 100, 10),
      b('2027-01-24', 5, 1)], '2026-12-25', '2027-01-24')
    expect(padded).toHaveLength(4)
    expect(padded[3]).toEqual({ label: 'W4', income: 5, expense: 1,
      detail: '15 Jan 2027 – 24 Jan 2027' })
  })
})
