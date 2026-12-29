// V3 spacing/alignment contract (28 Dec 2026): one 4pt rhythm,
// parent gap owns section spacing, cards carry no outer margin,
// touch/input floors survive.
import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
const cwd = (globalThis as unknown as { process: { cwd(): string } }).process.cwd()
const css = readFileSync(join(cwd, 'src/design-tokens.css'), 'utf8') + readFileSync(join(cwd, 'src/styles.css'), 'utf8')
describe('V3 spacing system', () => {
  it('semantic spacing tokens exist', () => {
    for (const name of ['--space-7', '--space-8', '--gutter',
      '--pad-card', '--pad-hero', '--pad-panel', '--gap-section',
      '--gap-row', '--row-pad-y']) {
      expect(css).toContain(`${name}:`)
    }
  })
  it('card pad 16, no outer margin; section gap owns rhythm', () => {
    expect(css).toContain('padding: var(--pad-card); margin: 0;')
    expect(css).toContain('gap: var(--gap-section);')
    expect(css).toContain('padding: var(--pad-hero);')
  })
  it('no off-grid spacing literals remain', () => {
    const decls = css.match(/(?:padding|margin|gap)(?:-[a-z]+)?\s*:[^;}]+/g) ?? []
    for (const d of decls) {
      expect(d).not.toMatch(/\b(?:1|2|3|6|7|9|10|11|14|18)px/)
      expect(d).not.toMatch(/\.\d+rem/)
    }
  })
  it('centering primitives: pills, icon buttons, empty state', () => {
    expect(css).toContain('justify-content: center;\n  min-height: 24px; line-height: 1.2')
    expect(css).toContain('display: grid; place-items: center; padding: 0; line-height: 1;')
    expect(css).toContain('justify-items: center; gap: var(--space-2);')
  })
  it('tab labels never wrap', () => {
    expect(css).toContain('white-space:nowrap;font-size:var(--text-xs)')
  })
  it('touch + input floors intact', () => {
    expect(css).toContain('min-height: 44px; padding: var(--row-pad-y) 0;')
    expect(css).toContain('width: 44px; height: 44px; padding: 0;')
    expect(css).toContain('min-height: 48px; box-sizing: border-box;')
    expect(css).toContain('--touch-min: 44px')
  })
})
