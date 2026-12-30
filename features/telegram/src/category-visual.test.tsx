import '@testing-library/jest-dom/vitest'
import { cleanup, render } from '@testing-library/react'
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
  it('cycleWeeks groups real daily buckets by cycle week', () => {
    const b = (d: string, income: number, expense: number) => ({
      label: d, period_start: d, income, expense,
      net: income - expense })
    expect(cycleWeeks([
      b('2026-12-20', 999, 999), // before cycle: excluded
      b('2026-12-25', 100, 10), b('2026-12-31', 0, 5),
      b('2027-01-01', 0, 7), b('2027-01-20', 50, 0),
    ], '2026-12-25')).toEqual([
      { label: 'W1', income: 100, expense: 15 },
      { label: 'W2', income: 0, expense: 7 },
      { label: 'W3', income: 0, expense: 0 },
      { label: 'W4', income: 50, expense: 0 },
    ])
    expect(cycleWeeks([], '2026-12-25')).toEqual([])
    // pads ghost weeks to full cycle, amounts stay zero
    expect(cycleWeeks([b('2026-12-25', 100, 10)],
      '2026-12-25', '2027-01-24')).toHaveLength(5)
  })
})
