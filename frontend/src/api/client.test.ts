import { describe, expect, it, vi } from 'vitest'
import { getJson } from './client'

describe('getJson', () => {
  it('normalizes API error responses', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ code: 'NOT_FOUND', message: 'Missing', details: null }),
      { status: 404, headers: { 'Content-Type': 'application/json' } },
    )))

    await expect(getJson('/missing')).rejects.toMatchObject({
      name: 'ApiClientError',
      code: 'NOT_FOUND',
      message: 'Missing',
    })
  })
})
