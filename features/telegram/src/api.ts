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

export type MiniAppSummary = {
  user: { first_name: string }
  position: {
    available_balance: number
    asset_accounts: { account_id: number; name: string; balance_as_of: number }[]
  }
  budget: {
    period: { start_date: string; end_date: string; overall_limit: number }
    parents: { id: number; name: string; ceiling: number; actual: number;
               remaining: number; utilization: number | null }[]
  } | null
  goals: { id: number; name: string; target_amount?: number;
           current_amount?: number; progress_percent?: number }[]
  monthly: { label: string; income: number; expense: number; surplus: number }[]
  recent: {
    id: number; tx_type: string; tx_date: string; description: string | null
    movements: { account: string; balance_delta: number }[]
  }[]
}

export async function getMiniAppSummary(initData: string): Promise<MiniAppSummary> {
  const response = await fetch('/api/miniapp/summary', {
    headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData },
  })
  if (!response.ok) throw new Error(`Mini App request failed: ${response.status}`)
  return response.json() as Promise<MiniAppSummary>
}
