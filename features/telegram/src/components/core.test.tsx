import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { EmptyState, Ring, SegmentedTabs } from './core'

describe('UI v2 core', () => {
  it('ring clamps percent and labels it in text', () => {
    render(<Ring value={150} max={100} label="Budget used" />)
    expect(screen.getByRole('img', { name: 'Budget used: 100 percent' })).toBeTruthy()
    expect(screen.getByText('100%')).toBeTruthy()
  })
  it('ring with no max shows 0, never NaN', () => {
    render(<Ring value={5} max={0} label="Credit limit" />)
    expect(screen.getByText('0%')).toBeTruthy()
  })
  it('segmented tabs report selection', () => {
    const onChange = vi.fn()
    render(<SegmentedTabs label="Budget views" value="budget" onChange={onChange}
      options={[{ id: 'budget', label: 'Budget' }, { id: 'insight', label: 'Insight' },
        { id: 'use', label: 'Utilisation' }]} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Insight' }))
    expect(onChange).toHaveBeenCalledWith('insight')
  })
  it('empty state is honest text', () => {
    render(<EmptyState title="Not enough data yet" hint="Add a transaction first." />)
    expect(screen.getByText('Not enough data yet')).toBeTruthy()
  })
})
