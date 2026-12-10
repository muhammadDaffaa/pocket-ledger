export type ApiHealth = {
  status: string
}

export type ApiError = {
  code: string
  message: string
  details: unknown
}

export type TransactionHistoryItem = {
  id: number
  edit_token?: string
  tx_type: 'EXPENSE' | 'INCOME' | 'TRANSFER' | 'BALANCE_CORRECTION' | 'LIABILITY_REPAYMENT' | 'LIABILITY_DISBURSEMENT'
  tx_date: string
  counterparty: string | null
  description: string | null
  budget_period_id: number | null
  budget_period: { start_date: string; end_date: string } | null
  items: Array<{
    category_id: number
    category: string
    parent_category: string
    subcategory: string | null
    classification: string
    description: string | null
    amount: number
  }>
  movements: Array<{
    account_id: number
    account: string
    role: string
    balance_delta: number
  }>
}

export type TransactionHistoryResponse = {
  items: TransactionHistoryItem[]
  total: number
  page: number
  page_size: number
  pages: number
}

export type DeletePreview = {
  has_balance_correction: boolean
  correction_id: number | null
  correction_transaction_id: number | null
  referenced_transaction_id: number | null
  related_movement_id: number | null
  affected_account_id: number | null
  affected_account_name: string | null
  correction_amount: number | null
}

export type TransactionActivityEvent = {
  id: number
  event_type: string
  occurred_at: string
  title: string
  summary: string
  reason: string | null
  changed_fields: Array<{
    field: string
    before: unknown
    after: unknown
  }>
  before: TransactionStateSnapshot | null
  after: TransactionStateSnapshot | null
  related_transaction_id: number | null
  related_movement_id: number | null
  affected_account_id: number | null
  affected_account_name: string | null
  amount: number | null
}

export type TransactionStateSnapshot = {
  id: number
  tx_type: string
  tx_date: string
  counterparty: string | null
  description: string | null
  budget_period_id: number | null
  items: Array<{
    id: number
    category_id: number
    description: string | null
    amount: number
  }>
  movements: Array<{
    id: number
    account_id: number
    role: string
    balance_delta: number
  }>
}

export type AccountResponse = {
  id: number
  name: string
  kind: string
  subtype: string
  is_reserved: boolean
  opening_balance: number
  opening_date: string
  active: boolean
  is_emergency_eligible: boolean
  current_balance?: number
  has_movements?: boolean
}

export type CategoryResponse = {
  id: number
  name: string
  tx_type: string
  active: boolean
  parent_category_id: number | null
  expense_classification: string
}

export type BudgetCurrentResponse = {
  period: {
    id: number
    start_date: string
    end_date: string
  } | null
}

export type BudgetParent = {
  id: number
  name: string
  ceiling: number
  allocated: number
  unallocated: number
  actual: number
  remaining: number
  width_percent: number | null
  health_status: string
  allocation_status: string
}

export type BudgetOverviewResponse = {
  period: {
    id: number
    start_date: string
    end_date: string
    overall_limit: number
    category_limits: Array<{ category_id: number; amount_limit: number }>
  }
  parents: BudgetParent[]
}

export type SavingsGoal = {
  id: number
  name: string
  active: boolean
  account_id: number
  account_name: string
  target_amount: number
  target_date: string
  current_saved: number
  remaining_to_target: number
  progress_percent: number
  planned_this_cycle: number
  actual_this_cycle: number
  remaining_this_cycle: number
  remaining_cycles: number | null
  suggested_amount_per_cycle: number | null
  estimated_completion: string | null
  projection_advisory: boolean
}

export type FinancialPositionAccount = {
  account_id: number
  name: string
  kind: string
  subtype: string
  balance_as_of: number
  active: boolean
  reserved: boolean
}

export type FinancialPosition = {
  as_of: string
  available_balance: number
  tracked_assets: number
  tracked_liabilities: number
  tracked_net_worth: number
  asset_accounts: FinancialPositionAccount[]
  liability_accounts: FinancialPositionAccount[]
}

export type CashFlowBucket = {
  period_start: string
  period_end_exclusive: string
  label: string
  income: number
  expense: number
  surplus: number
}

export type CashFlowResponse = {
  mode: string
  cycle_count: number
  as_of: string
  buckets: CashFlowBucket[]
}

export type FundingResponse = {
  period_income?: number
  period_expense?: number
  period_net_cash_flow?: number
  total_expense: number
  credit_funded_amount: number
  credit_funded_percent: number
}

export type ExpenseClassificationResponse = {
  essential_expense?: number
  lifestyle_expense?: number
  unclassified_expense?: number
  financial_expense?: number
  other_expense?: number
}

export type EmergencyFundResponse = {
  eligible_emergency_assets: number
  monthly_essential_expense: number
  coverage_months: number | null
  essential_expense: number
  month_count: number
}
