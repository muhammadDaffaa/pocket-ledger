import type { ApiError } from '../types/api'

export class ApiClientError extends Error {
  readonly code: string
  readonly details: unknown

  constructor(error: ApiError) {
    super(error.message)
    this.name = 'ApiClientError'
    this.code = error.code
    this.details = error.details
  }
}

export async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path, {
    headers: { Accept: 'application/json' },
  })

  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new ApiClientError({
      code: payload?.code ?? 'HTTP_ERROR',
      message: payload?.message ?? `Request failed with status ${response.status}`,
      details: payload?.details ?? null,
    })
  }

  return response.json() as Promise<T>
}
