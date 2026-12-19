export type ApiHealth = {
  status: string
}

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

export const SESSION_EXPIRED_MESSAGE =
  'Session expired — close and reopen the Mini App. ' +
  'Unsaved budget draft numbers are kept and will reappear.'

/** One place that turns a failed Mini App response into a user message.
 *  A 401 "initData expired" (Mini App open longer than the backend auth
 *  window) becomes a friendly instruction instead of raw jargon; the
 *  auth window itself is unchanged. */
export async function miniAppError(
  response: Response, fallback: string, validationMessage?: string,
): Promise<Error> {
  const d = await response.json().catch(() => ({})) as { detail?: string }
  if (response.status === 401 && d.detail === 'initData expired') {
    return new Error(SESSION_EXPIRED_MESSAGE)
  }
  if (d.detail === 'Request validation failed' && validationMessage) {
    return new Error(validationMessage)
  }
  return new Error(d.detail ?? `${fallback}: ${response.status}`)
}

export type LinkedAccount = { id: number; name: string; kind: string;
                              active?: boolean }

export type BudgetHealth = {
  period: { id?: number; start_date: string; end_date: string;
            overall_limit: number; is_current?: boolean }
  parents: { id: number; name: string; tx_type?: string; ceiling: number;
             actual: number; expense_actual?: number;
             allocation_actual?: number;
             suggested_accounts?: LinkedAccount[]
             linked_accounts?: LinkedAccount[]
             remaining: number; utilization: number | null
             allocated?: number; unallocated?: number
             children?: { id: number; name: string; tx_type?: string;
                          allocated: number; actual: number;
                          suggested_accounts?: LinkedAccount[]
                          linked_accounts?: LinkedAccount[] }[] }[]
}

export type MiniAppSummary = {
  environment?: 'production' | 'test'
  user: { first_name: string }
  position: {
    available_balance: number
    tracked_assets: number
    tracked_liabilities: number
    tracked_net_worth: number
    asset_accounts: { account_id: number; name: string; subtype?: string; balance_as_of: number; currency?: string; reserved?: boolean; active?: boolean; opening_balance?: number; movement_count?: number }[]
    liability_accounts: { account_id: number; name: string; subtype?: string;
                          balance_as_of: number; active?: boolean; opening_balance?: number; movement_count?: number }[]
    fx_estimate?: {
      rate: number; rate_date: string; source: string; stale: boolean
      usd_cents: number; estimated_usd_idr: number
      estimated_total_assets: number; estimated_net_worth: number
    } | null
  }
  budget: BudgetHealth | null
  budgets?: BudgetHealth[]
  budget_periods?: { id: number; start_date: string; end_date: string;
                     overall_limit: number; is_current: boolean; tx_count: number }[]
  budget_planning?: {
    has_active: boolean; future_count: number; max_future: number
    can_create_next: boolean
    next_start_date: string | null; next_end_date: string | null
    active_start_date: string | null; active_end_date: string | null
  }
  budget_config: { cycle_type: string; payday_anchor: number | null } | null
  goals: { id: number; name: string; target_amount?: number;
           current_amount?: number; progress_percent?: number }[]
  monthly: { label: string; income: number; expense: number; surplus: number
             snapshot_date?: string; is_partial?: boolean
             tracked_assets?: number; tracked_liabilities?: number
             tracked_net_worth?: number; available_balance?: number
             debt_to_asset_ratio?: number | null
             net_worth_change?: number | null }[]
  recurring?: RecurringCalendar
  recent: RecentTransaction[]
  recent_total?: number
}

export type RecentTransaction = {
  id: number; tx_type: string; tx_date: string; description: string | null
  category_id: number | null
  allocation_category_id?: number | null
  allocation_amount?: number | null
  allocation_category?: string | null
  movements: { account_id: number; account: string; balance_delta: number }[]
}

export type TransactionHistoryPage = {
  items: RecentTransaction[]
  total: number
  page: number
  page_size: number
  pages: number
}

export async function getMiniAppSummary(initData: string): Promise<MiniAppSummary> {
  const response = await fetch('/api/miniapp/summary', {
    headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData },
  })
  if (!response.ok) throw await miniAppError(response, 'Mini App request failed')
  return response.json() as Promise<MiniAppSummary>
}

export async function getTransactionHistory(
  initData: string, page: number, pageSize = 5,
): Promise<TransactionHistoryPage> {
  const r = await fetch(
    `/api/miniapp/transactions/history?page=${page}&page_size=${pageSize}`,
    { headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'History failed')
  return r.json() as Promise<TransactionHistoryPage>
}

export type FormData = {
  environment?: 'production' | 'test'
  categories: { id: number; name: string; tx_type: string; parent_category_id?: number | null; active?: boolean; suggested_accounts?: LinkedAccount[]; linked_accounts?: LinkedAccount[] }[]
  budget_period_id: number | null
  budget_periods?: { id: number; start_date: string; end_date: string; overall_limit: number; is_current: boolean }[]
  writes_enabled: boolean
}
export async function getFormData(initData: string): Promise<FormData> {
  const r = await fetch('/api/miniapp/form-data', { headers: { 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'Form data failed')
  return r.json() as Promise<FormData>
}
export async function createTransaction(initData: string, body: unknown): Promise<{ id: number }> {
  const r = await fetch('/api/miniapp/transactions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    throw await miniAppError(r, 'Create failed',
      'Check your entries — amounts must be numbers above 0.')
  }
  return r.json() as Promise<{ id: number }>
}

export async function deleteTransaction(initData: string, id: number): Promise<void> {
  const r = await fetch(`/api/miniapp/transactions/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete failed')
}

async function postMiniApp(initData: string, path: string, body: unknown) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    throw await miniAppError(r, 'Failed',
      'Check your entries — name is required, amounts must be numbers above 0.')
  }
  return r.json()
}

export function setBudgetCeiling(initData: string, categoryId: number, ceiling: number,
                                 budgetPeriodId?: number | null) {
  return postMiniApp(initData, '/api/miniapp/budget-ceiling',
    { category_id: categoryId, ceiling, budget_period_id: budgetPeriodId ?? null })
}

export function createSavingsGoal(initData: string, body: {
  name: string; account_id: number; target_amount: number; target_date: string | null
}) {
  return postMiniApp(initData, '/api/miniapp/savings-goals', body)
}

export function setBudgetConfig(initData: string, cycleType: string, anchor: number | null) {
  return postMiniApp(initData, '/api/miniapp/budget-config',
    { cycle_type: cycleType, payday_anchor: anchor })
}
export function setOverallLimit(initData: string, overallLimit: number,
                                budgetPeriodId?: number | null) {
  return postMiniApp(initData, '/api/miniapp/budget-overall-limit',
    { overall_limit: overallLimit, budget_period_id: budgetPeriodId ?? null })
}
export function createBudgetPeriod(initData: string, action: 'current' | 'next') {
  return postMiniApp(initData, '/api/miniapp/budget-period', { action })
}

export function setBudgetPlan(initData: string, categoryId: number,
                              ceiling: number,
                              allocations: Record<number, number>,
                              budgetPeriodId?: number | null) {
  return postMiniApp(initData, '/api/miniapp/budget-plan',
    { category_id: categoryId, ceiling, allocations,
      budget_period_id: budgetPeriodId ?? null })
}

export function setBudgetAllocations(initData: string, categoryId: number,
                                     allocations: Record<number, number>,
                                     budgetPeriodId?: number | null) {
  return postMiniApp(initData, '/api/miniapp/budget-allocations',
    { category_id: categoryId, allocations, budget_period_id: budgetPeriodId ?? null })
}

export function linkCategoryAccount(initData: string, categoryId: number,
                                    accountId: number) {
  return postMiniApp(initData,
    `/api/miniapp/categories/${categoryId}/account-links`,
    { account_id: accountId })
}

export async function unlinkCategoryAccount(initData: string,
    categoryId: number, accountId: number): Promise<{ unlinked: boolean }> {
  const r = await fetch(
    `/api/miniapp/categories/${categoryId}/account-links/${accountId}`,
    { method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'Unlink account failed')
  return r.json() as Promise<{ unlinked: boolean }>
}

export async function deleteCategory(initData: string, id: number):
    Promise<{ deleted: boolean; deactivated: boolean }> {
  const r = await fetch(`/api/miniapp/categories/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete category failed')
  return r.json() as Promise<{ deleted: boolean; deactivated: boolean }>
}

export async function deleteAccount(initData: string, id: number):
    Promise<{ deleted: boolean; deactivated: boolean }> {
  const r = await fetch(`/api/miniapp/accounts/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete account failed')
  return r.json() as Promise<{ deleted: boolean; deactivated: boolean }>
}

export async function deleteBudgetPeriod(initData: string, id: number):
    Promise<{ deleted: boolean }> {
  const r = await fetch(`/api/miniapp/budget-period/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete budget period failed')
  return r.json() as Promise<{ deleted: boolean }>
}

export type RecurringCalendar = {
  period_start: string
  period_end: string
  today: string
  total_period: number
  total_remaining: number
  remaining_count: number
  items: RecurringItem[]
  remaining_items: RecurringItem[]
  global_next_due?: RecurringOccurrence | null
  overdue?: RecurringOccurrence[]
  days: { date: string; day: number; is_today: boolean; is_past: boolean
          total: number
          items: RecurringOccurrence[]
          transactions?: CalendarTx[] }[]
  views?: { calendar: RecurringCalendar; payday: RecurringCalendar }
  view?: 'calendar' | 'payday'
  month?: string
  offset?: number
  is_current?: boolean
}
export type CalendarTx = { id: number; tx_type: string
  description: string; raw_description?: string; amount: number
  category_id?: number | null; category_name: string | null
  allocation_category_id?: number | null
  movements?: { account_id: number; balance_delta: number }[] }
export type RecurringOccurrence = {
  obligation_id: number; name: string; date: string; amount: number
  paid_amount: number; remaining_amount: number
  payment_status: 'paid' | 'partial' | 'unpaid'
  status: 'past' | 'today' | 'upcoming'
  overdue: boolean; days_late: number
  category_id: number | null; account_id: number | null
  pay_type: 'EXPENSE' | 'LIABILITY_REPAYMENT'
}
export type RecurringItem = {
  id: number; name: string; amount: number; due_day: number
  start_date?: string | null; end_date?: string | null
  category_id: number | null; category_name: string | null
  account_id?: number | null; account_name?: string | null
  occurrences: RecurringOccurrence[]
  next_due: string | null
}

export function createRecurringObligation(initData: string, body: {
  name: string; amount: number; due_day: number
  category_id: number | null
  account_id?: number | null
  start_date?: string | null; end_date?: string | null
}) {
  return postMiniApp(initData, '/api/miniapp/recurring-obligations', body)
}

export async function deleteRecurringObligation(
    initData: string, id: number): Promise<{ deleted: boolean }> {
  const r = await fetch(`/api/miniapp/recurring-obligations/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete recurring obligation failed')
  return r.json() as Promise<{ deleted: boolean }>
}


/** One recurring calendar window for a selected month / payday
 *  offset (Alex 15 Dec 2026: selectable calendar months). */
export async function getRecurringCalendar(
  initData: string, view: 'calendar' | 'payday',
  month?: string, offset = 0,
): Promise<RecurringCalendar> {
  const q = new URLSearchParams({ view, offset: String(offset) })
  if (view === 'calendar' && month) q.set('month', month)
  const r = await fetch(`/api/miniapp/recurring-calendar?${q}`, {
    headers: { Accept: 'application/json',
               'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Calendar request failed')
  return r.json() as Promise<RecurringCalendar>
}
