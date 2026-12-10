import type { SavingsGoal } from '../../types/api'
import { formatDate } from '../../utils/format'
import { Carousel } from '../ui/Carousel'

export function SavingsGoalsCarousel({ goals }: { goals: SavingsGoal[] }) {
  if (goals.length === 0) return <p className="overview-muted">No active savings goals.</p>
  return (
    <Carousel label="Savings goals" className="overview-goals overview-goals-carousel">
      {goals.map((goal) => (
        <div key={goal.id}>
          <strong>{goal.name}</strong>
          <span>{goal.progress_percent.toFixed(1)}%</span>
          <p>{goal.account_name} · Target {formatDate(goal.target_date)}</p>
          <div className="overview-progress"><span style={{ width: `${Math.min(Math.max(goal.progress_percent, 0), 100)}%` }} /></div>
        </div>
      ))}
    </Carousel>
  )
}
