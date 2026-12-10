import type { SavingsGoal } from '../../types/api'
import { formatIdr, formatDate } from '../../utils/format'

export function GoalCard({ goal }: { goal: SavingsGoal }) {
  return (
    <article className="plan-goal">
      <div className="plan-goal-heading">
        <strong>{goal.name}</strong>
        <span>{goal.progress_percent.toFixed(1)}%</span>
      </div>
      <p>{goal.account_name} · Target {formatDate(goal.target_date)}</p>
      <div className="plan-progress plan-progress-goal">
        <span style={{ width: `${Math.min(Math.max(goal.progress_percent, 0), 100)}%` }} />
      </div>
      <div className="plan-goal-metrics">
        <div><span>Saved</span><strong>{formatIdr(goal.current_saved)}</strong></div>
        <div><span>Target</span><strong>{formatIdr(goal.target_amount)}</strong></div>
        <div><span>Remaining</span><strong>{formatIdr(goal.remaining_to_target)}</strong></div>
      </div>
    </article>
  )
}
