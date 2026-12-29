// @ts-expect-error @types/node not installed; vitest runs on node
import { readFileSync } from 'node:fs'
// @ts-expect-error @types/node not installed; vitest runs on node
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
const cwd = (globalThis as unknown as { process: { cwd(): string } }).process.cwd()
const css = readFileSync(join(cwd, 'src/design-tokens.css'), 'utf8') + readFileSync(join(cwd, 'src/styles.css'), 'utf8')
describe('pressed/selected affordance', () => {
  it('ring token flips light/dark', () => {
    expect(css).toContain('--press-ring: #174e43')
    expect(css).toContain('--press-ring: #d4ef71')
  })
  it('active, pressed, selected, expanded all ringed', () => {
    expect(css).toContain('button:active:not(:disabled)')
    expect(css).toContain('button[aria-pressed="true"]')
    expect(css).toContain('button[aria-selected="true"]')
    expect(css).toContain('button[aria-expanded="true"]')
    expect(css).toContain('.pl-tabbar button.on')
    expect(css).toContain('.pl-page-switch button.is-active')
  })
})
