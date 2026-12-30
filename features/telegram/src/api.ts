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

export type DebtItem = {
  account_id: number | null; name: string; subtype: string
  owed: number; share_pct: number | null
  credit_limit: number | null; utilization_pct: number | null
  available_limit: number | null
  recorded_principal: number | null; paid_recorded: number | null
  remaining_pct: number | null
  installment: { amount: number; due_day: number
    remaining_count: number; total_count?: number | null
    paid_count?: number | null; window_total: number | null
    next_due: string | null } | null
}

export type DebtHealthData = {
  cc_owed: number; other_debt: number; total_debt: number
  debt_items?: DebtItem[]
  debt_remaining?: {
    owed_with_basis: number; recorded_principal: number | null
    paid_recorded: number | null; remaining_pct: number | null
    paid_pct: number | null; basis_coverage_pct: number | null
    total_debt: number
  }
  wife_reimburse_owed: number; wife_reimburse_claim_count: number
  wife_reimburse_total_claimed?: number; wife_reimburse_paid?: number
  monthly_income: number | null; income_period: string | null
  income_is_current_cycle: boolean
  fixed_debt_service: number; cc_debt_service: number
  cc_service_basis: string; monthly_debt_service: number
  debt_service_ratio_pct: number | null; dsr_status: string | null
  total_debt_income_multiple: number | null; multiple_status: string | null
}

export type MiniAppSummary = {
  environment?: 'production' | 'test'
  user: { first_name: string }
  position: {
    available_balance: number
    tracked_assets: number
    tracked_liabilities: number
    tracked_net_worth: number
    asset_accounts: { account_id: number; name: string; subtype?: string; balance_as_of: number; currency?: string; description?: string | null; reserved?: boolean; active?: boolean; opening_balance?: number; movement_count?: number }[]
    liability_accounts: { account_id: number; name: string; subtype?: string;
                          balance_as_of: number; description?: string | null; active?: boolean; opening_balance?: number; movement_count?: number;
                          credit_limit?: number | null; utilization_pct?: number | null; available_limit?: number | null }[]
    fx_estimate?: {
      rate: number; rate_date: string; source: string; stale: boolean
      usd_cents: number; estimated_usd_idr: number
      estimated_total_assets: number; estimated_net_worth: number
    } | null
  }
  budget: BudgetHealth | null
  debt_health?: DebtHealthData | null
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
           target_date?: string | null;
           account_id?: number | null; account_name?: string | null;
           account_ids?: number[];
           linked_accounts?: GoalLinkedAccount[];
           fx?: GoalFx | null; conversion_missing?: boolean;
           current_saved?: number; current_amount?: number;
           progress_percent?: number }[]
  monthly: { label: string; income: number; expense: number; surplus: number
             snapshot_date?: string; is_partial?: boolean
             tracked_assets?: number; tracked_liabilities?: number
             tracked_net_worth?: number; available_balance?: number
             debt_to_asset_ratio?: number | null
             net_worth_change?: number | null }[]
  recurring?: RecurringCalendar
  reimbursement?: { label: string; amount: number;
                    claim_count: number } | null
  dividend?: DividendSummary | null
  recent: RecentTransaction[]
  recent_total?: number
}

export type RecentTransaction = {
  id: number; tx_type: string; tx_date: string; description: string | null
  category_id: number | null
  allocation_category_id?: number | null
  allocation_amount?: number | null
  allocation_category?: string | null
  // Wife-reimbursement linkage when the backend sends it; absent
  // today, UI must skip badges gracefully (API gap, 20 Dec 2026).
  funding?: string | null
  reimbursement_claim_id?: number | null
  items?: { category_id: number; category?: string; amount: number }[]
  movements: { account_id: number; account: string; balance_delta: number }[]
}

export type TransactionHistoryPage = {
  items: RecentTransaction[]
  total: number
  page: number
  page_size: number
  pages: number
  daily_subtotals?: {
    tx_date: string; income: number; expense: number; net: number
  }[]
}

export type TransactionFilters = {
  q?: string; txType?: string
  accountId?: number | null; categoryId?: number | null
  startDate?: string; endDate?: string
}

export async function getMiniAppSummary(initData: string): Promise<MiniAppSummary> {
  const response = await fetch('/api/miniapp/summary', {
    headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData },
  })
  if (!response.ok) throw await miniAppError(response, 'Mini App request failed')
  return response.json() as Promise<MiniAppSummary>
}

export type CashflowPeriod = '7d' | '30d' | '3m' | '6m' | '12m'
export type CashflowBucket = {
  label: string; period_start?: string; period_end_exclusive?: string
  income: number; expense: number; net: number; is_partial?: boolean
}

/** Read-only Insights buckets (V2.2 Phase D). Transfers are never
 *  income/expense server-side. Older backends 404 — caller shows an
 *  honest error; the 6m view is seeded from the summary payload. */
export async function getCashflow(
  initData: string, period: CashflowPeriod,
): Promise<CashflowBucket[]> {
  const r = await fetch(`/api/miniapp/insights/cashflow?period=${period}`, {
    headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Cash flow failed')
  const body = await r.json() as { buckets: CashflowBucket[] }
  return body.buckets
}

export type ExpenseCategoryMode = 'cycle' | 'month'
export type ExpenseByCategory = {
  as_of: string; mode: ExpenseCategoryMode
  months: number; cycles: number; total: number
  bucket_count: number; active_buckets: number
  avg_per_active_bucket: number
  categories: { category_id: number | null; name: string
                total: number }[]
  buckets: {
    key: string; month: string; label: string; short_label: string
    period_start: string; period_end: string
    budget_period_id: number | null
    is_partial: boolean; total: number
    segments: { category_id: number | null; name: string
                amount: number }[]
  }[]
}

/** Read-only expense stacked by parent category. mode=cycle
 *  buckets by assigned budget period (aligned with ceilings);
 *  mode=month by calendar tx_date. EXPENSE items only server-side;
 *  transfers excluded. Older backends 404 — caller shows an
 *  honest error. */
export async function getExpenseByCategory(
  initData: string, mode: ExpenseCategoryMode = 'cycle',
): Promise<ExpenseByCategory> {
  const r = await fetch(
    `/api/miniapp/insights/expense-by-category?mode=${mode}`
    + (mode === 'cycle' ? '&cycles=6' : '&months=12'), {
      headers: { Accept: 'application/json',
                 'X-Telegram-Init-Data': initData },
    })
  if (!r.ok) throw await miniAppError(r, 'Expense by category failed')
  return r.json() as Promise<ExpenseByCategory>
}

export type AccountTrendRange = '30d' | 'cycles'
export type AccountTrend = {
  as_of: string; range: AccountTrendRange
  accounts: { id: number; name: string; kind: string
              subtype: string; currency: string; reserved: boolean
              included_in_idr_totals: boolean }[]
  selected_account: { id: number; name: string; kind: string
                      currency: string } | null
  excluded_currencies: { currency: string; account_count: number }[]
  buckets: {
    key: string; label: string; short_label: string
    period_start: string; period_end: string; snapshot_date: string
    budget_period_id: number | null; is_partial: boolean
    available: number; total_assets: number; debt: number
    account_balance: number | null; balance_corrections: number
  }[]
}

/** Read-only balance trend from opening + movements. Available /
 *  Total assets / Debt are distinct IDR series; non-IDR accounts
 *  are excluded from IDR totals (selected account balance stays
 *  native units). Older backends 404 — caller shows an honest
 *  error, never an invented line. */
export async function getAccountTrend(
  initData: string, range: AccountTrendRange,
  accountId?: number | null,
): Promise<AccountTrend> {
  const q = accountId ? `&account_id=${accountId}` : ''
  const r = await fetch(
    `/api/miniapp/insights/account-trend?range=${range}${q}`, {
      headers: { Accept: 'application/json',
                 'X-Telegram-Init-Data': initData },
    })
  if (!r.ok) throw await miniAppError(r, 'Balance trend failed')
  return r.json() as Promise<AccountTrend>
}

export type MonthlyFlow = {
  label: string; period_start: string; as_of: string
  is_partial: boolean
  opening_available: number; income: number; expense: number
  surplus: number
  transfers_net: number; transfers_in: number; transfers_out: number
  other_movements: number; closing_available: number
}

/** Read-only monthly flow diagram figures (V2.2 Phase E). Transfers
 *  are separate, never income/expense. Older backends 404 — caller
 *  falls back to summary figures with transfers marked MISSING. */
export async function getMonthlyFlow(
  initData: string,
): Promise<MonthlyFlow> {
  const r = await fetch('/api/miniapp/insights/monthly-flow', {
    headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Monthly flow failed')
  return r.json() as Promise<MonthlyFlow>
}

export type PeriodComparison = {
  as_of: string; has_current: boolean; has_previous: boolean
  periods: {
    budget_period_id: number; label: string; short_label: string
    period_start: string; period_end: string
    is_current: boolean; is_partial: boolean
    income: number; expense: number; net: number
    expense_paid?: number; debt_repayment?: number
    cash_outflow?: number
    repayments?: { account_id: number | null; name: string
      amount: number; count: number; sources: string[] }[]
  }[]
  comparison: {
    day_n: number; current_period_id: number
    current_start: string; current_end: string
    current_expense: number
    previous_period_id: number | null
    previous_start: string | null; previous_window_end: string | null
    previous_expense: number | null
    delta: number | null; delta_pct: number | null
    categories: {
      category_id: number | null; name: string
      current: number; previous: number; delta: number
      direction: 'up' | 'down'
    }[]
  } | null
}

/** Read-only payday-period comparison (UI v2 Fase 3): last up to 6
 *  started budget periods in vs out, current vs previous at the
 *  same day N, top-5 category deltas — all backend-computed,
 *  transfers never expense. Older backends 404 — caller shows an
 *  honest unavailable state, never an invented comparison. */
export async function getPeriodComparison(
  initData: string,
): Promise<PeriodComparison> {
  const r = await fetch('/api/miniapp/insights/period-comparison?periods=6', {
    headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Period comparison failed')
  return r.json() as Promise<PeriodComparison>
}

export async function getTransactionHistory(
  initData: string, page: number, pageSize = 5,
  filters: TransactionFilters = {},
): Promise<TransactionHistoryPage> {
  const params = new URLSearchParams({
    page: String(page), page_size: String(pageSize),
  })
  if (filters.q?.trim()) params.set('q', filters.q.trim())
  if (filters.txType) params.set('tx_type', filters.txType)
  if (filters.accountId) params.set('account_id', String(filters.accountId))
  if (filters.categoryId) params.set('category_id', String(filters.categoryId))
  if (filters.startDate) params.set('start_date', filters.startDate)
  if (filters.endDate) params.set('end_date', filters.endDate)
  const r = await fetch(
    `/api/miniapp/transactions/history?${params.toString()}`,
    { headers: { Accept: 'application/json', 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'History failed')
  return r.json() as Promise<TransactionHistoryPage>
}

export type FormData = {
  environment?: 'production' | 'test'
  categories: { id: number; name: string; tx_type: string; parent_category_id?: number | null; active?: boolean; suggested_accounts?: LinkedAccount[]; linked_accounts?: LinkedAccount[] }[]
  wife_gift?: { parent_category_id: number | null; parent_category_name: string; gift_category_id: number | null; gift_category_name: string }
  budget_period_id: number | null
  budget_periods?: { id: number; start_date: string; end_date: string; overall_limit: number; is_current: boolean }[]
  writes_enabled: boolean
}
export async function getFormData(initData: string): Promise<FormData> {
  const r = await fetch('/api/miniapp/form-data', { headers: { 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'Form data failed')
  return r.json() as Promise<FormData>
}
export async function setWifeGiftParent(initData: string, input: { parentCategoryId: number } | { newParentName: string }): Promise<NonNullable<FormData['wife_gift']> & { moved_existing_category: boolean; created_parent_category?: boolean }> {
  const r = await fetch('/api/miniapp/settings/wife-gift-parent', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': initData },
    body: JSON.stringify('newParentName' in input
      ? { new_parent_name: input.newParentName }
      : { parent_category_id: input.parentCategoryId }),
  })
  if (!r.ok) throw await miniAppError(r, 'Failed to save gift category',
    'Pick an active main Expense category for Hadiah / uang saku istri.')
  return r.json()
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

export type GoalLinkedAccount = {
  account_id: number; name: string; description: string | null
  currency: string; balance: number; balance_idr: number | null
  reserved: boolean; active: boolean
}

export type GoalFx = {
  pair: string; rate: number; rate_date: string; source: string
  fetched_at: string | null; stale: boolean
}

export type SavingsGoalBody = {
  name: string; account_ids: number[]
  target_amount: number; target_date: string | null
}

export function createSavingsGoal(initData: string, body: SavingsGoalBody) {
  return postMiniApp(initData, '/api/miniapp/savings-goals', body)
}

export async function updateSavingsGoal(
    initData: string, id: number, body: SavingsGoalBody):
    Promise<{ id: number; name: string; account_id: number | null;
              account_name: string | null; account_ids: number[];
              account_names: string[];
              linked_accounts: GoalLinkedAccount[];
              previous_account_id: number | null;
              previous_account_name: string | null;
              previous_account_ids: number[];
              previous_account_names: string[];
              removed_account_ids: number[]; unlinked: boolean;
              target_amount: number; target_date: string | null }> {
  const r = await fetch(`/api/miniapp/savings-goals/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json',
               'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw await miniAppError(r, 'Edit savings goal failed')
  return r.json()
}

export async function deleteSavingsGoal(initData: string, id: number):
    Promise<{ deleted: boolean; deactivated: boolean;
              account_released: boolean;
              account_reserved_unchanged?: boolean }> {
  const r = await fetch(`/api/miniapp/savings-goals/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete savings goal failed')
  return r.json() as Promise<{ deleted: boolean; deactivated: boolean;
                               account_released: boolean;
                               account_reserved_unchanged?: boolean }>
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

export async function updateCategory(initData: string, id: number, body: {
  name: string; tx_type: string; parent_category_id: number | null
}): Promise<{ id: number; name: string; tx_type: string;
              parent_category_id: number | null }> {
  const r = await fetch(`/api/miniapp/categories/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json',
               'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw await miniAppError(r, 'Edit category failed')
  return r.json()
}

export async function deleteCategory(initData: string, id: number):
    Promise<{ deleted: boolean; deactivated: boolean }> {
  const r = await fetch(`/api/miniapp/categories/${id}`, {
    method: 'DELETE', headers: { 'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) throw await miniAppError(r, 'Delete category failed')
  return r.json() as Promise<{ deleted: boolean; deactivated: boolean }>
}

export async function updateAccount(initData: string, id: number, body: {
  name?: string; subtype?: string; is_reserved?: boolean; active?: boolean
  description?: string | null; credit_limit?: number | null
}): Promise<{ id: number; name: string; subtype: string;
              is_reserved: boolean; active: boolean;
              description: string | null; currency: string;
              credit_limit?: number | null }> {
  const r = await fetch(`/api/miniapp/accounts/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json',
               'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw await miniAppError(r, 'Edit account failed')
  return r.json()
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
  bill_statuses?: RecurringOccurrence[]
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
  actual_paid_amount?: number; savings_amount?: number
  paid_date?: string | null; paid_early_days?: number
  next_due_date?: string | null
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



/** Wife reimbursement (Model A accrual, 20 Dec 2026). The wife is
 *  never an account: no wife balance exists in any payload. Only
 *  the household claim (payable) is tracked. */
export type ReimbursementClaim = {
  id: number; claimant: string; amount: number
  purchase_date: string; category_id: number
  category_name: string | null; description: string | null
  status: string; status_label: string
  settled_amount: number; outstanding_amount: number
  waived_amount: number; cancelled_amount: number
  cancel_reason?: string | null; waive_reason?: string | null
  expense_transaction_id: number | null
  created_by_actor: string | null; created_at: string | null
  settlements?: ReimbursementSettlement[]
  notifications?: { id: number; event: string; recipient_role: string
                    status: string; message_id: number | null
                    error: string | null
                    settlement_id: number | null
                    created_at: string | null }[]
}
export type ReimbursementSettlement = {
  id: number; claim_id: number; amount_paid: number
  repay_amount: number; gift_amount: number; excess_as: string
  paid_date: string; source_account_id: number
  source_account_name: string | null; method: string
  note: string | null; repay_transaction_id: number | null
  gift_transaction_id: number | null
  gift_category_id?: number | null; gift_category_created: boolean
  created_by_actor: string | null; created_at: string | null
}
export type GiftCeiling = {
  category_id: number; category_name: string; ceiling_set: boolean
  ceiling_amount: number | null; actual_after: number
  remaining: number | null; budget_period_id: number
} | null
export type CreateClaimResult = ReimbursementClaim & {
  duplicate_warning: { claim_ids: number[]; message: string } | null
  budget_period_id?: number
  notifications?: unknown[]
}
export type ClaimListResult = {
  claims: ReimbursementClaim[]
  outstanding_total: number; outstanding_count: number
}
export type SettlementResult = {
  settlement: ReimbursementSettlement; claim: ReimbursementClaim
  repay_amount: number; gift_amount: number
  gift_category_created: boolean; gift_ceiling: GiftCeiling
  source_account_id: number; source_balance_after: number
  liquid_total_after: number; outstanding_after: number
  notifications?: unknown[]
}
export type DeleteSettlementResult = {
  deleted_settlement_id: number; claim: ReimbursementClaim
  source_account_id: number | null
  source_balance_after: number | null
  liquid_total_after: number; outstanding_after: number
  notifications?: unknown[]
}

async function reimbRequest<T>(initData: string, path: string,
                               init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json',
               'X-Telegram-Init-Data': initData },
  })
  if (!r.ok) {
    throw await miniAppError(r, 'Reimbursement failed',
      'Check your entries — amounts must be numbers above 0.')
  }
  return r.json() as Promise<T>
}

export function createReimbursementClaim(initData: string, body: {
  amount: number; purchase_date: string; category_id: number
  description?: string | null; idempotency_key?: string
}): Promise<CreateClaimResult> {
  return reimbRequest(initData, '/api/miniapp/reimbursement/claims',
    { method: 'POST', body: JSON.stringify(body) })
}

export function listReimbursementClaims(
  initData: string, opts?: { status?: string; outstandingOnly?: boolean },
): Promise<ClaimListResult> {
  const q = new URLSearchParams()
  if (opts?.status) q.set('status', opts.status)
  if (opts?.outstandingOnly) q.set('outstanding_only', 'true')
  const qs = q.toString()
  return reimbRequest(initData,
    `/api/miniapp/reimbursement/claims${qs ? `?${qs}` : ''}`)
}

export function getReimbursementClaim(
  initData: string, id: number,
): Promise<ReimbursementClaim> {
  return reimbRequest(initData, `/api/miniapp/reimbursement/claims/${id}`)
}

export function settleReimbursementClaim(initData: string, claimId: number,
  body: {
    amount_paid: number; source_account_id: number; paid_date: string
    method: 'transfer' | 'cash'; note?: string | null
    excess_as: 'gift'; idempotency_key?: string
  }): Promise<SettlementResult> {
  return reimbRequest(initData,
    `/api/miniapp/reimbursement/claims/${claimId}/settlements`,
    { method: 'POST', body: JSON.stringify(body) })
}

export function updateReimbursementSettlement(
  initData: string, settlementId: number,
  body: { amount_paid?: number; source_account_id?: number
          paid_date?: string; method?: 'transfer' | 'cash'
          note?: string | null },
): Promise<SettlementResult> {
  return reimbRequest(initData,
    `/api/miniapp/reimbursement/settlements/${settlementId}`,
    { method: 'PATCH', body: JSON.stringify(body) })
}

export function deleteReimbursementSettlement(
  initData: string, settlementId: number,
): Promise<DeleteSettlementResult> {
  return reimbRequest(initData,
    `/api/miniapp/reimbursement/settlements/${settlementId}`,
    { method: 'DELETE' })
}

export function closeReimbursementClaim(
  initData: string, claimId: number,
  kind: 'cancel' | 'waive', reason: string,
): Promise<ReimbursementClaim & { closed_remainder_amount?: number }> {
  return reimbRequest(initData,
    `/api/miniapp/reimbursement/claims/${claimId}/${kind}`,
    { method: 'POST', body: JSON.stringify({ reason }) })
}

export type DividendNext = {
  id: number; ticker: string; amount_idr: number
  status: 'EXPECTED' | 'RECEIVED'
  cum_date: string | null; pay_date: string | null
  received_date: string | null; note: string | null
}

export type StockHolding = {
  ticker: string; market: string; currency: string; quantity: number
  avg_cost: number; cost_basis: number; last_price: number | null
  price_date: string | null; market_value: number | null
  growth: number | null; growth_percent: number | null
  dividend_received: number | null
  dividend_yield_on_cost_percent: number | null
  total_return: number | null; total_return_percent: number | null
  allocation_percent: number | null; source_note: string | null
}
export type StockHoldingGroup = {
  currency: string; items: StockHolding[]; priced_cost_basis: number
  priced_market_value: number; growth: number
  growth_percent: number | null; dividend_received: number | null
  priced_dividend_received?: number | null
  total_return?: number | null
  total_return_percent?: number | null
  missing_dividend_count?: number
  snapshot_date?: string | null
  unpriced_cost_basis?: number
  missing_price_count: number
}
export type DividendCalendarMonth = {
  month: string
  expected_idr: number; expected_count: number
  received_idr: number; received_count: number
  expected: DividendNext[]; received: DividendNext[]
}
export type DividendCalendar = {
  months: DividendCalendarMonth[]
  undated_expected_count: number
  projection: {
    status: 'ESTIMATE' | 'NO_ESTIMATE'; basis: string
    next_12m_expected_idr: number; announced_count: number
    monthly_idr: number | null
  }
}
export type NextDividend = DividendNext & {
  days_until_cum: number | null
  days_until_pay: number | null
  overdue: boolean
}
export type StockbitDraftRow = {
  trade_date: string; ticker: string; side: 'BUY' | 'SELL'
  quantity_shares: number; price: number
  unit_assumed_shares: boolean; duplicate_in_file: boolean
  fingerprint: string
}
export type StockbitDraft = {
  rows: StockbitDraftRow[]
  positions: { ticker: string; quantity_shares: number
               avg_cost: number | null; cost_basis: number
               blocked: boolean; closed: boolean }[]
  warnings: string[]
  batch_fingerprint: string | null
  already_imported: boolean
  writes_performed: boolean
}
export type DividendSummary = {
  year: number
  received_ytd_idr: number
  expected_total_idr: number
  target_idr: number | null
  target_percent: number | null
  estimate_monthly_idr: number
  estimate_inputs: { received_ytd_idr: number
                     expected_total_idr: number; months: number }
  yield_status: 'MISSING'
  next: DividendNext[]
  received_count: number
  journey?: {
    total_received_idr: number
    received_count: number
    months_active: number
    monthly: { month: string; amount_idr: number
               cumulative_idr: number
               segments?: { ticker: string
                            amount_idr: number }[] }[]
    tickers?: { ticker: string; total_idr: number }[]
    first_received: { date: string; ticker: string
                      amount_idr: number } | null
    best_month: { month: string; amount_idr: number } | null
  }
  calendar?: DividendCalendar
  next_dividend?: NextDividend | null
  savings?: {
    items: { name: string; label: string; currency: string
             balance: number; is_reserved: boolean
             description: string | null }[]
    totals: Record<string, number>; count: number
  }
  holdings: { groups: StockHoldingGroup[]; count: number }
}

export type DividendBody = {
  ticker: string; amount_idr: number
  status: 'EXPECTED' | 'RECEIVED'
  cum_date: string | null; pay_date: string | null
  received_date: string | null; note: string | null
}

async function dividendRequest<T>(
  initData: string, path: string, method: string, body: unknown,
  fallback: string,
): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json',
               Accept: 'application/json',
               'X-Telegram-Init-Data': initData },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw await miniAppError(r, fallback)
  return r.json() as Promise<T>
}

export function createDividend(initData: string, body: DividendBody) {
  return dividendRequest<DividendNext>(
    initData, '/api/miniapp/dividends', 'POST', body,
    'Failed to save dividend')
}

export function markDividendReceived(initData: string, id: number) {
  return dividendRequest<DividendNext & { already_received: boolean }>(
    initData, `/api/miniapp/dividends/${id}/receive`, 'POST', {},
    'Failed to mark as received')
}

export function setDividendTarget(initData: string,
                                  targetIdr: number | null) {
  return dividendRequest<{ target_idr: number | null }>(
    initData, '/api/miniapp/dividends/target', 'PUT',
    { target_idr: targetIdr }, 'Failed to save target')
}

/** Stockbit PDF import (DEVTEST only; server 404s in production).
 *  Draft parses and writes nothing; confirm is a separate
 *  explicit call with confirm=true. Never auto-write. */
export async function stockbitImportDraft(
  initData: string, file: File,
): Promise<StockbitDraft> {
  const form = new FormData()
  form.append('file', file)
  const r = await fetch('/api/miniapp/dividends/stockbit-import/draft', {
    method: 'POST',
    headers: { Accept: 'application/json',
               'X-Telegram-Init-Data': initData },
    body: form,
  })
  if (!r.ok) throw await miniAppError(r, 'Failed to read PDF draft')
  return r.json() as Promise<StockbitDraft>
}

export function stockbitImportConfirm(
  initData: string, rows: StockbitDraftRow[],
) {
  return dividendRequest<{
    updated_tickers: string[]
    skipped: { ticker: string; reason: string }[]
    warnings: string[]
  }>(initData, '/api/miniapp/dividends/stockbit-import/confirm',
     'POST', { rows, confirm: true }, 'Failed to confirm import')
}

export type AccountBreakdown = {
  budget_period_id: number; period_start: string; period_end: string
  total: number
  items: { account_id: number; name: string; amount: number }[]
}
export async function getAccountBreakdown(
  initData: string, budgetPeriodId: number,
): Promise<AccountBreakdown> {
  const r = await fetch(
    `/api/miniapp/insights/account-breakdown?budget_period_id=${budgetPeriodId}`,
    { headers: { Accept: 'application/json',
                 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'Account breakdown failed')
  return r.json() as Promise<AccountBreakdown>
}

export type CustomRange = {
  start: string; end: string; income: number; expense: number
  net: number
  expense_paid?: number; debt_repayment?: number
  cash_outflow?: number
  repayments?: { account_id: number | null; name: string
    amount: number; count: number; sources: string[] }[]
  segments: { category_id: number | null; name: string; amount: number }[]
  accounts: { account_id: number; name: string; amount: number }[]
  available: number; total_assets: number; debt: number
}
export async function getCustomRange(
  initData: string, start: string, end: string,
): Promise<CustomRange> {
  const r = await fetch(
    `/api/miniapp/insights/custom-range?start=${start}&end=${end}`, {
      headers: { Accept: 'application/json',
                 'X-Telegram-Init-Data': initData } })
  if (!r.ok) throw await miniAppError(r, 'Custom range failed')
  return r.json() as Promise<CustomRange>
}
