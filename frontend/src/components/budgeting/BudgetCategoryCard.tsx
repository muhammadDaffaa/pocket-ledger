import type { BudgetParent } from '../../types/api'
import { formatIdr } from '../../utils/format'

export function BudgetCategoryCard({ parent }: { parent: BudgetParent }) {
  return (
    <article className="plan-category">
      <div className="plan-category-name">
        <strong>{parent.name}</strong>
        <span>{parent.health_status}</span>
      </div>
      <div className="plan-category-metrics">
        <div><span>Ceiling</span><strong>{formatIdr(parent.ceiling)}</strong></div>
        <div><span>Actual</span><strong>{formatIdr(parent.actual)}</strong></div>
        <div><span>Remaining</span><strong className={parent.remaining < 0 ? 'plan-negative' : ''}>
          {parent.remaining < 0 ? `Over by ${formatIdr(Math.abs(parent.remaining))}` : formatIdr(parent.remaining)}
        </strong></div>
      </div>
      <div className="plan-progress" aria-label={`${parent.name} spending progress`}>
        <span style={{ width: `${Math.min(Math.max(parent.width_percent ?? 0, 0), 100)}%` }} />
      </div>
    </article>
  )
}
