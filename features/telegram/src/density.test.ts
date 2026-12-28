// V2.3 Phase 3: density rules exist and touch/input floors survive.
import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
const css = readFileSync(join((globalThis as unknown as { process: { cwd(): string } }).process.cwd(), 'src/styles.css'), 'utf8')
describe('V2.3 Phase 3 density', () => {
  it('tighter card/pane rhythm', () => {
    expect(css).toContain('border-radius: 20px; padding: 14px; margin: 0 0 10px;')
    expect(css).toContain('gap: var(--space-2); min-width: 0;')
  })
  it('tab labels never wrap', () => {
    expect(css).toContain('white-space:nowrap;font-size:var(--text-xs)')
  })
  it('touch + input floors intact', () => {
    expect(css).toContain('min-height: 44px; padding: 6px 0;')
    expect(css).toContain('min-height: 48px; box-sizing: border-box;')
    expect(css).toContain('--touch-min: 44px')
  })
})
