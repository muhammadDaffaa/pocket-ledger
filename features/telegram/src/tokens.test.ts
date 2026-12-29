import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
const cwd = (globalThis as unknown as { process: { cwd(): string } }).process.cwd()
const tokens = readFileSync(join(cwd, 'src/design-tokens.css'), 'utf8')
const css = tokens + readFileSync(join(cwd, 'src/styles.css'), 'utf8')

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
  it('legacy aliases and chip orphans are gone (V2 Phase 1)', () => {
    expect(css).not.toContain('--tma-')
    expect(css).not.toContain('.chip-')
  })
  it('V2 foundation scales exist and are used', () => {
    for (const name of ['--text-micro', '--text-xs', '--text-sm',
      '--text-base', '--text-md', '--text-lg', '--text-xl',
      '--text-display', '--space-1', '--space-6', '--radius-sm',
      '--radius-pill', '--shadow-card', '--focus-ring',
      '--motion-fast', '--motion-slow', '--debt-loan', '--chart-pos']) {
      expect(css).toContain(`${name}:`)
    }
    const sizes = new Set(css.match(/font-size: [^;}]+/g))
    expect(sizes.size).toBeLessThanOrEqual(8)
  })
  it('only the token blocks plus the font-size root remain', () => {
    const roots = css.match(/^:root(?:\[data-theme="dark"\])?\s*\{/gm) ?? []
    // light tokens, dark tokens (design-tokens.css), font-size root (styles.css)
    expect(roots).toHaveLength(3)
  })
  it('effective light/dark values match the pre-G1 cascade', () => {
    expect(css).toContain('--bg: #eef4ef')
    expect(css).toContain('--bg: #0e1512')
    expect(css).toContain('--border: #cfdfd2')
    expect(css).toContain('--border: #33463b')
    expect(css).toContain('--surface-sage-soft: #eaf3ea')
    expect(css).toContain('--surface-sage-soft: #182620')
  })
})

describe('UI v2 typography (Fase 1)', () => {
  it('system font only, no webfont, no CDN', () => {
    expect(tokens).toContain('--font-sans: system-ui')
    expect(css).not.toContain('@font-face')
    expect(css).not.toContain('fonts.googleapis')
    expect(css).not.toContain('fonts.gstatic')
  })
  it('weight/leading tokens used, stray 650 gone', () => {
    for (const name of ['--weight-regular', '--weight-semibold',
      '--weight-bold', '--weight-extrabold', '--leading-tight',
      '--leading-snug', '--leading-normal', '--leading-relaxed']) {
      expect(css).toContain(`${name}:`)
    }
    expect(css).not.toContain('font-weight: 650')
    expect(css).toContain('font-variant-numeric: tabular-nums')
  })
})
