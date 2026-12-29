import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
const cwd = (globalThis as unknown as { process: { cwd(): string } }).process.cwd()
const css = readFileSync(join(cwd, 'src/design-tokens.css'), 'utf8') + readFileSync(join(cwd, 'src/styles.css'), 'utf8')

// V2.2 Phase C contract: layout caps + breakpoints + touch floor.
// Arithmetic per width: docs/V2.2_RESPONSIVE_DESIGN_SPEC.md.
describe('responsive layout (V2.2 Phase C)', () => {
  it('caps phone shell/tabbar and widens at 768/1024', () => {
    expect(css).toContain('--layout-phone: 560px')
    expect(css).toContain('--layout-wide: 1120px')
    expect(css).toContain('width: min(100%, var(--layout-phone))')
    expect(css).toContain('@media (min-width: 768px)')
    expect(css).toContain('@media (min-width: 1024px)')
    expect(css).toContain('@media (max-width: 380px)')
  })
  it('multi-column Home/Budget/Settings, capped form/read panes', () => {
    expect(css).toContain('.pl-tabpane-home, .pl-tabpane-budget, .pl-settings')
    expect(css).toContain('grid-template-columns: repeat(2, minmax(0, 1fr))')
    expect(css).toContain('width: min(100%, var(--layout-form))')
    expect(css).toContain('width: min(100%, var(--layout-read))')
  })
  it('no page overflow; sheet/toast stay in viewport', () => {
    expect(css).toContain('overflow-x: clip')
    expect(css).toContain('width: min(100vw, var(--sheet-max))')
    expect(css).toContain('width: min(calc(100vw - var(--space-6)), 440px)')
    expect(css).not.toContain('.pl-cal')
    expect(css).toContain('--touch-min: 44px')
  })
})
