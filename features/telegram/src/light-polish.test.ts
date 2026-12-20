import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
const css = readFileSync(join((globalThis as unknown as { process: { cwd(): string } }).process.cwd(), 'src/styles.css'), 'utf8')

// Contract for the 21 Dec 2026 light + eye-catching polish: motion
// stays restrained and interruptible, bars are composite-only,
// mobile-native platform fixes and reduced-motion stay in place.
describe('light polish CSS contract', () => {
  it('tab switch and theme flip are instant (high-frequency)', () => {
    expect(css).toContain('.tma-tabpane { animation: none; }')
    expect(css).toContain('body, .tma-card, .tma-tabbar, .tma-sheet { transition: none; }')
  })
  it('progress bars animate transform, never width', () => {
    expect(css).toContain('transform-origin: left center')
    expect(css).toContain('transition: transform .25s ease-out')
    expect(css).not.toContain('transition: width')
  })
  it('mobile-native: no tap flash, manipulation, no scroll chain', () => {
    expect(css).toContain('-webkit-tap-highlight-color: transparent')
    expect(css).toContain('touch-action: manipulation')
    expect(css).toContain('overscroll-behavior-y: contain')
    expect(css).toContain('scrollbar-gutter: stable')
  })
  it('tab bar has no backdrop blur repaint cost', () => {
    expect(css).toContain('backdrop-filter: none')
  })
  it('reduced motion removes press scale and bar transition', () => {
    const tail = css.slice(css.lastIndexOf('@media (prefers-reduced-motion: reduce)'))
    expect(tail).toContain('transform: none')
    expect(tail).toContain('animation: none')
  })
  it('hero danger signal and env badges stay distinct', () => {
    expect(css).toContain('.tma-hero-danger')
    expect(css).toContain('.tma-env-prod')
  })
})
