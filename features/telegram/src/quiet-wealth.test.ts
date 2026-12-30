import { describe, expect, it } from 'vitest'
// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
import { TABS } from './ui-shared'
const cwd = (globalThis as unknown as { process: { cwd(): string } }).process.cwd()
const tokens = readFileSync(join(cwd, 'src/tokens-v3.css'), 'utf8')
const journey = readFileSync(join(cwd, 'src/screens/journey-v3.css'), 'utf8')

describe('Quiet Wealth design lock', () => {
  it('nav is Home | Transactions | Budget | Perjalanan (Add center)', () => {
    expect(TABS.map((t) => t.label)).toEqual(
      ['Home', 'Transactions', 'Budget', 'Perjalanan'])
  })
  it('tokens are pine/jade/ivory/amber, Plus Jakarta Sans', () => {
    for (const v of ['#183B32', '#A8C5B1', '#F5F2EA', '#B98751',
      '#101613', 'Plus Jakarta Sans']) {
      expect(tokens).toContain(v)
    }
  })
  it('pixel clone: dense flat, Plus Jakarta Sans only, no serif', () => {
    for (const v of ['PIXEL CLONE', '#FBFAF6', '#14382E',
      '.qw-cat-chip', '.qw-bar-in', '.qw-cat-grid', '.qw-delta']) {
      expect(tokens).toContain(v)
    }
    expect(tokens).not.toContain('Georgia')
    expect(journey).not.toContain('Georgia')
    expect(tokens).not.toContain('fonts.googleapis')
  })
  it('indigo and Manrope retired from token + journey layers', () => {
    for (const css of [tokens, journey]) {
      expect(css.toLowerCase()).not.toContain('#5b54e8')
      expect(css.toLowerCase()).not.toContain('#8b8cff')
      expect(css).not.toContain('Manrope')
    }
  })
})
