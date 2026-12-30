import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import {
  CategoryChip, DONUT_COLORS, FlowBars, RateBars,
  categoryVisual,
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

  it('bars + trendlines: both parameters kept, line+dots on tops', () => {
    // jsdom has no layout: stub measured geometry so the
    // overlay (bar-top points) renders deterministically.
    const stub = (prop: string, get: (el: HTMLElement) => number) =>
      Object.defineProperty(HTMLElement.prototype, prop,
        { configurable: true, get() { return get(this) } })
    stub('clientWidth', () => 320)
    stub('clientHeight', () => 104)
    stub('offsetWidth', () => 16)
    stub('offsetTop', () => 20)
    stub('offsetLeft', (el) => {
      const group = el.parentElement
      const idx = group?.parentElement
        ? [...group.parentElement.children].indexOf(group) : 0
      return idx * 80 + (el.dataset.trend === 'out' ? 26 : 6)
    })
    try {
      const { container } = render(<FlowBars incomeLabel="Income"
        expenseLabel="Expense" buckets={[
          { label: 'W1', income: 100, expense: 40 },
          { label: 'W2', income: 50, expense: 80 },
          { label: 'W3', income: 70, expense: 30 }]} />)
      // bars retained for both parameters
      expect(container.querySelectorAll('.qw-bar-in'))
        .toHaveLength(3)
      expect(container.querySelectorAll('.qw-bar-out'))
        .toHaveLength(3)
      // one trendline per parameter, dots at every bar top
      const lines = container.querySelectorAll(
        '[data-trend-line] polyline')
      expect(lines).toHaveLength(2)
      expect(container.querySelector(
        '[data-trend-line="in"] polyline'))
        .toHaveAttribute('stroke', '#256B4E')
      expect(container.querySelector(
        '[data-trend-line="out"] polyline'))
        .toHaveAttribute('stroke', '#B97F35')
      expect(container.querySelectorAll(
        '[data-trend-line="in"] circle')).toHaveLength(3)
      expect(container.querySelectorAll(
        '[data-trend-line="out"] circle')).toHaveLength(3)
      // flat: no shadow/outline/filter on overlay
      const svg = container.querySelector('.qw-trend-overlay')
      expect(svg?.getAttribute('style')).toBeNull()
    } finally {
      for (const prop of ['clientWidth', 'clientHeight',
        'offsetWidth', 'offsetTop', 'offsetLeft']) {
        // @ts-expect-error test stub cleanup
        delete HTMLElement.prototype[prop]
      }
    }
  })
  it('savings rate: bars + trendline, tooltip date+rate+net', () => {
    const stub = (prop: string, v: number) =>
      Object.defineProperty(HTMLElement.prototype, prop,
        { configurable: true, get: () => v })
    stub('clientWidth', 320); stub('clientHeight', 104)
    stub('offsetWidth', 22); stub('offsetTop', 30)
    stub('offsetLeft', 10)
    try {
      const { container } = render(<RateBars buckets={[
        { label: 'Nov', detail: '25 Nov 2026 – 24 Dec 2026',
          rate: 31, net: 3456790, income: 11111111 },
        { label: 'Dec', detail: '25 Dec 2026 – 24 Jan 2027',
          rate: 81, net: 8969755, income: 11111111 }]} />)
      expect(container.querySelectorAll('.qw-bar'))
        .toHaveLength(2)
      expect(container.querySelectorAll(
        '[data-trend-line="rate"] polyline')).toHaveLength(1)
      expect(container.querySelectorAll(
        '[data-trend-line="rate"] circle')).toHaveLength(2)
      fireEvent.click(screen.getByRole('button',
        { name: /^Dec,/ }))
      const tip = screen.getByRole('tooltip')
      expect(tip).toHaveTextContent(
        'Dec · 25 Dec 2026 – 24 Jan 2027')
      expect(tip).toHaveTextContent('Savings rate81%')
      expect(tip).toHaveTextContent('NetRp8.969.755')
    } finally {
      for (const prop of ['clientWidth', 'clientHeight',
        'offsetWidth', 'offsetTop', 'offsetLeft']) {
        // @ts-expect-error test stub cleanup
        delete HTMLElement.prototype[prop]
      }
    }
  })
})
