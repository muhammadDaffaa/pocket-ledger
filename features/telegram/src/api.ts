import type { ApiHealth } from '../../../frontend/src/types/api'

export type MiniAppEnvironment = 'telegram' | 'browser'

export function getMiniAppEnvironment(): MiniAppEnvironment {
  return typeof window.Telegram?.WebApp === 'undefined' ? 'browser' : 'telegram'
}

export async function getApiHealth(): Promise<ApiHealth> {
  const baseUrl = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8013'
  const response = await fetch(`${baseUrl}/api/v1/health`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) throw new Error(`API health request failed: ${response.status}`)
  return response.json() as Promise<ApiHealth>
}
