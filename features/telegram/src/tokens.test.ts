import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
const css = readFileSync(join((globalThis as unknown as { process: { cwd(): string } }).process.cwd(), 'src/styles.css'), 'utf8')

// G1 contract (28 Dec 2026): design tokens live in ONE block at the
// top of styles.css (light + dark), semantic names primary, legacy
// names as aliases. No new dated :root override layers below.
describe('design token consolidation', () => {
  it('semantic tokens exist for light and dark', () => {
    for (const name of ['--bg', '--surface', '--text', '--text-muted',
      '--accent', '--border', '--pos', '--neg', '--warn']) {
      expect(css).toContain(`${name}:`)
    }
    expect(css).toContain(':root[data-theme="dark"]')
  })
  it('legacy aliases resolve through semantic tokens', () => {
    expect(css).toContain('--tma-bg: var(--bg)')
    expect(css).toContain('--card: var(--surface)')
    expect(css).toContain('--sage-soft: var(--surface-sage-soft)')
  })
  it('only the token blocks plus the font-size root remain', () => {
    const roots = css.match(/^:root(?:\[data-theme="dark"\])?\s*\{/gm) ?? []
    // light tokens, dark tokens, font-size/line-height root
    expect(roots).toHaveLength(3)
  })
  it('effective light/dark values match the pre-G1 cascade', () => {
    expect(css).toContain('--bg: #f2f7f0')
    expect(css).toContain('--bg: #0e1512')
    expect(css).toContain('--border: #cfdfd2')
    expect(css).toContain('--border: #33463b')
    expect(css).toContain('--surface-sage-soft: #eaf3ea')
    expect(css).toContain('--surface-sage-soft: #182620')
  })
})
