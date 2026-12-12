import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  getMiniAppSummary, setBudgetPlan, SESSION_EXPIRED_MESSAGE,
} from './api'

afterEach(() => { vi.unstubAllGlobals() })

const jsonResponse = (status: number, body: unknown) => new Response(
  JSON.stringify(body),
  { status, headers: { 'Content-Type': 'application/json' } },
)

describe('Mini App error mapping', () => {
  it('maps 401 initData expired to a friendly session message on save', async () => {
    vi.stubGlobal('fetch', vi.fn(async () =>
      jsonResponse(401, { detail: 'initData expired' })))
    await expect(setBudgetPlan('signed', 10, 500000, {}, 1))
      .rejects.toThrow(SESSION_EXPIRED_MESSAGE)
    expect(SESSION_EXPIRED_MESSAGE).not.toMatch(/initData/)
    expect(SESSION_EXPIRED_MESSAGE).toMatch(/close and reopen/i)
    expect(SESSION_EXPIRED_MESSAGE).toMatch(/draft/i)
  })

  it('maps 401 initData expired on load too', async () => {
    vi.stubGlobal('fetch', vi.fn(async () =>
      jsonResponse(401, { detail: 'initData expired' })))
    await expect(getMiniAppSummary('signed'))
      .rejects.toThrow(SESSION_EXPIRED_MESSAGE)
  })

  it('keeps other backend details untouched', async () => {
    vi.stubGlobal('fetch', vi.fn(async () =>
      jsonResponse(422, { detail: 'Allocations exceed the ceiling.' })))
    await expect(setBudgetPlan('signed', 10, 1, {}, 1))
      .rejects.toThrow('Allocations exceed the ceiling.')
  })
})
