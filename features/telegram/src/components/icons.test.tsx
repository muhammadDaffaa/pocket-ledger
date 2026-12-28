import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Icon } from './icons'
describe('V2.3 Phase 4 SVG icons', () => {
  it('decorative svg, currentColor stroke', () => {
    const { container } = render(<Icon name="home" />)
    const svg = container.querySelector('svg')!
    expect(svg.getAttribute('aria-hidden')).toBe('true')
    expect(svg.getAttribute('stroke')).toBe('currentColor')
    expect(svg.getAttribute('focusable')).toBe('false')
  })
})
