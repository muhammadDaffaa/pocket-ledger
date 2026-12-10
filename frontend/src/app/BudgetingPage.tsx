import { useEffect, useState } from 'react'
import { getJson } from '../api/client'
import type { BudgetOverviewResponse, SavingsGoal } from '../types/api'
import { BudgetCategoryCard } from '../components/budgeting/BudgetCategoryCard'
import { GoalCard } from '../components/budgeting/GoalCard'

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

export function BudgetingPage() {
  const [budget, setBudget] = useState<BudgetOverviewResponse | null>(null)
  const [goals, setGoals] = useState<SavingsGoal[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([
      getJson<BudgetOverviewResponse>('/api/v1/budgets/current'),
      getJson<SavingsGoal[]>('/api/v1/savings-goals'),
    ]).then(([budgetPayload, goalPayload]) => {
      setBudget(budgetPayload)
      setGoals(goalPayload)
    }).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : 'Budget overview unavailable'))
      .finally(() => setLoading(false))
  }, [])

  return (
    <main className="plan-shell">
      <header className="plan-header">
        <div>
          <p className="app-eyebrow">PLANNING WORKSPACE</p>
          <h1>Budgeting</h1>
        </div>
        <a className="plan-jinja-link" href="/budgeting">Open full budgeting</a>
      </header>

      {loading && <div className="plan-state" role="status">Loading budget overview...</div>}
      {!loading && error && <div className="plan-state plan-error" role="alert">{error}</div>}

      {!loading && !error && budget && (
        <>
          <section className="plan-period" aria-label="Current budget period">
            <div>
              <span>Selected cycle</span>
              <strong>{formatDate(budget.period.start_date)} – {formatDate(budget.period.end_date)}</strong>
            </div>
            <div>
              <span>Overall limit</span>
              <strong>{formatIdr(budget.period.overall_limit)}</strong>
            </div>
          </section>

          <section className="plan-section" aria-labelledby="budget-spending-title">
            <header>
              <div><h2 id="budget-spending-title">Spending plan</h2><p>Actual spending and plan health for active categories.</p></div>
            </header>
            {budget.parents.length === 0 ? (
              <div className="plan-empty">No active Expense categories.</div>
            ) : (
              <div className="plan-category-list">
                {budget.parents.map((parent) => <BudgetCategoryCard key={parent.id} parent={parent} />)}
              </div>
            )}
          </section>

          <section className="plan-section" aria-labelledby="budget-goals-title">
            <header>
              <div><h2 id="budget-goals-title">Savings goals</h2><p>Progress toward configured targets.</p></div>
            </header>
            {goals.length === 0 ? (
              <div className="plan-empty">No active savings goals.</div>
            ) : (
              <div className="plan-goals">
                {goals.map((goal) => <GoalCard key={goal.id} goal={goal} />)}
              </div>
            )}
          </section>
        </>
      )}
    </main>
  )
}
