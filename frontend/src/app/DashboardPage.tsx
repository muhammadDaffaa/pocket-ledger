import { useEffect, useMemo, useState } from 'react'
import { getJson } from '../api/client'
import type {
  BudgetOverviewResponse,
  EmergencyFundResponse,
  ExpenseClassificationResponse,
  FinancialPosition,
  FundingResponse,
  CashFlowResponse,
  SavingsGoal,
} from '../types/api'
import { PeriodSelector } from '../components/dashboard/PeriodSelector'
import type { PeriodChoice } from '../components/dashboard/PeriodSelector'
import { KpiGrid } from '../components/dashboard/KpiGrid'
import { AccountsCarousel } from '../components/dashboard/AccountsCarousel'
import { SavingsGoalsCarousel } from '../components/dashboard/SavingsGoalsCarousel'


function formatIdr(amount: number): string {
  return new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0,
  }).format(amount)
}

function formatDate(dateValue: string): string {
  return new Date(`${dateValue}T00:00:00`).toLocaleDateString('id-ID', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function numberValue(value: unknown): number {
  return typeof value === 'number' ? value : 0
}

export function DashboardPage() {
  const [choice, setChoice] = useState<PeriodChoice>('pay-cycle')
  const [customFrom, setCustomFrom] = useState('')
  const [customTo, setCustomTo] = useState('')
  const [budget, setBudget] = useState<BudgetOverviewResponse | null>(null)
  const [position, setPosition] = useState<FinancialPosition | null>(null)
  const [cashFlow, setCashFlow] = useState<CashFlowResponse | null>(null)
  const [funding, setFunding] = useState<FundingResponse | null>(null)
  const [classification, setClassification] = useState<ExpenseClassificationResponse | null>(null)
  const [goals, setGoals] = useState<SavingsGoal[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryKey, setRetryKey] = useState(0)
  const [retrying, setRetrying] = useState(false)

  const today = new Date()
  const todayIso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`

  const resolvedPeriod = useMemo(() => {
    if (choice === 'pay-cycle' && budget) {
      return { start: budget.period.start_date, end: budget.period.end_date, label: 'Pay cycle' }
    }
    if (choice === 'month') {
      const start = new Date(today.getFullYear(), today.getMonth(), 1)
      const end = new Date(today.getFullYear(), today.getMonth() + 1, 0)
      return {
        start: `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, '0')}-${String(start.getDate()).padStart(2, '0')}`,
        end: `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`,
        label: 'This month',
      }
    }
    if (choice === 'last-month') {
      const start = new Date(today.getFullYear(), today.getMonth() - 1, 1)
      const end = new Date(today.getFullYear(), today.getMonth(), 0)
      return {
        start: `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, '0')}-${String(start.getDate()).padStart(2, '0')}`,
        end: `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`,
        label: 'Last month',
      }
    }
    return { start: customFrom, end: customTo, label: 'Custom range' }
  }, [choice, budget, customFrom, customTo, todayIso])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')

    Promise.allSettled([
      getJson<BudgetOverviewResponse>('/api/v1/budgets/current'),
      getJson<FinancialPosition>(`/api/v1/analytics/financial-position?as_of=${todayIso}`),
      getJson<SavingsGoal[]>('/api/v1/savings-goals'),
    ]).then((results) => {
      if (cancelled) return
      const [budgetResult, positionResult, goalResult] = results
      if (budgetResult.status === 'fulfilled') setBudget(budgetResult.value)
      if (positionResult.status === 'fulfilled') setPosition(positionResult.value)
      if (goalResult.status === 'fulfilled') setGoals(goalResult.value)

      const failed = results.find((result) => result.status === 'rejected')
      if (failed?.status === 'rejected') {
        const cause = failed.reason
        setError(cause instanceof Error ? cause.message : 'Dashboard data is temporarily unavailable.')
      }
    }).finally(() => {
      if (!cancelled) {
        setLoading(false)
        setRetrying(false)
      }
    })

    return () => { cancelled = true }
  }, [todayIso, retryKey])

  useEffect(() => {
    if (!resolvedPeriod.start || !resolvedPeriod.end) {
      setCashFlow(null)
      setFunding(null)
      setClassification(null)
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError('')
    const mode = choice === 'pay-cycle' ? 'PAY_CYCLE' : 'CALENDAR_MONTH'
    Promise.all([
      getJson<CashFlowResponse>(`/api/v1/analytics/cash-flow?as_of=${todayIso}&mode=${mode}&cycles=6`),
      getJson<FundingResponse>(`/api/v1/analytics/funding?start_date=${resolvedPeriod.start}&end_date=${resolvedPeriod.end}`),
      getJson<ExpenseClassificationResponse>(`/api/v1/analytics/expense-classification?start_date=${resolvedPeriod.start}&end_date=${resolvedPeriod.end}`),
      getJson<EmergencyFundResponse>(`/api/v1/analytics/emergency-fund?start_date=${resolvedPeriod.start}&end_date=${resolvedPeriod.end}`),
    ]).then(([cashFlowPayload, fundingPayload, classificationPayload, _emergencyPayload]) => {
      if (cancelled) return
      setCashFlow(cashFlowPayload)
      setFunding(fundingPayload)
      setClassification(classificationPayload)
    }).catch((cause: unknown) => {
      if (!cancelled) setError(cause instanceof Error ? cause.message : 'Period data unavailable')
    }).finally(() => {
      if (!cancelled) setLoading(false)
    })
    return () => { cancelled = true }
  }, [choice, resolvedPeriod.start, resolvedPeriod.end, todayIso, retryKey])

  const retryDashboard = () => {
    if (retrying || loading) return
    setRetrying(true)
    setRetryKey((value) => value + 1)
  }

  const buckets = cashFlow?.buckets ?? []
  const latestBucket = buckets[buckets.length - 1] ?? null
  const fundingTotal = numberValue(funding?.total_expense)
  const essential = numberValue(classification?.essential_expense)
  const lifestyle = numberValue(classification?.lifestyle_expense)
  const unclassified = numberValue(classification?.unclassified_expense)
  const assetAccounts = position?.asset_accounts ?? []
  const liabilityAccounts = position?.liability_accounts ?? []
  const accounts: Array<{
    account_id: number
    name: string
    subtype: string
    kind: string
    balance: number
    type: 'ASSET' | 'LIABILITY'
  }> = [
    ...assetAccounts.map((account) => ({
      account_id: account.account_id,
      name: account.name,
      subtype: account.subtype,
      kind: account.kind,
      balance: account.balance_as_of,
      type: 'ASSET' as const,
    })),
    ...liabilityAccounts.map((account) => ({
      account_id: account.account_id,
      name: account.name,
      subtype: account.subtype,
      kind: account.kind,
      balance: account.balance_as_of,
      type: 'LIABILITY' as const,
    })),
  ]

  return (
    <main className="overview-shell">
      <header className="overview-header">
        <div>
          <p className="app-eyebrow">FINANCIAL OVERVIEW</p>
          <h1>Dashboard</h1>
        </div>
      </header>

      <PeriodSelector
        choice={choice}
        customFrom={customFrom}
        customTo={customTo}
        resolvedLabel={resolvedPeriod.label}
        resolvedRange={resolvedPeriod.start && resolvedPeriod.end ? `${formatDate(resolvedPeriod.start)} – ${formatDate(resolvedPeriod.end)}` : ''}
        onChoiceChange={setChoice}
        onCustomFromChange={setCustomFrom}
        onCustomToChange={setCustomTo}
      />

      {retrying && <div className="overview-state" role="status">Retrying dashboard...</div>}
      {loading && !retrying && <div className="overview-state" role="status">Loading dashboard...</div>}
      {!loading && error && (
        <div className="overview-state overview-error" role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="overview-retry"
            onClick={retryDashboard}
            disabled={retrying}
          >
            {retrying ? 'Retrying...' : 'Retry'}
          </button>
        </div>
      )}

      {!loading && !error && (
        <>
          <KpiGrid position={position} todayIso={todayIso} />

          <AccountsCarousel
            accounts={accounts}
            asOf={position?.as_of ? String(position.as_of) : todayIso}
          />

          <section className="overview-grid">
            <article className="overview-card">
              <header><h2>Cash flow</h2><p>{resolvedPeriod.label}</p></header>
              {latestBucket ? (
                <dl>
                  <div><dt>Income</dt><dd>{formatIdr(numberValue(latestBucket.income))}</dd></div>
                  <div><dt>Expense</dt><dd>{formatIdr(numberValue(latestBucket.expense))}</dd></div>
                  <div><dt>Surplus</dt><dd>{formatIdr(numberValue(latestBucket.surplus))}</dd></div>
                </dl>
              ) : <p className="overview-muted">No cash-flow bucket returned.</p>}
            </article>

            <article className="overview-card">
              <header><h2>Funding</h2><p>Backend expense funding totals</p></header>
              <dl>
                <div><dt>Total expense</dt><dd>{formatIdr(fundingTotal)}</dd></div>
                <div><dt>Credit funded</dt><dd>{formatIdr(numberValue(funding?.credit_funded_amount))}</dd></div>
                <div><dt>Credit funded share</dt><dd>{numberValue(funding?.credit_funded_percent).toFixed(1)}%</dd></div>
              </dl>
              {numberValue(funding?.credit_funded_percent) > 0 && (
                <p className="overview-insight">Credit funded {numberValue(funding?.credit_funded_percent).toFixed(1)}% of period spending.</p>
              )}
            </article>

            <article className="overview-card">
              <header><h2>Expense classification</h2><p>Selected period</p></header>
              <dl>
                <div><dt>Essential</dt><dd>{formatIdr(essential)}</dd></div>
                <div><dt>Lifestyle</dt><dd>{formatIdr(lifestyle)}</dd></div>
                <div><dt>Unclassified</dt><dd>{formatIdr(unclassified)}</dd></div>
              </dl>
            </article>

            <article className="overview-card">
              <header><h2>Savings goals</h2><p>Current state</p></header>
              <SavingsGoalsCarousel goals={goals} />
            </article>
          </section>
        </>
      )}
    </main>
  )
}
