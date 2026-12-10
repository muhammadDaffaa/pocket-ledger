import { formatIdr, formatDate } from '../../utils/format'
import type { FinancialPosition } from '../../types/api'

type KpiGridProps = {
  position: FinancialPosition | null
  todayIso: string
}

export function KpiGrid({ position, todayIso }: KpiGridProps) {
  return (
    <section className="overview-kpis" aria-label="Financial position">
      <article>
        <span>Available Money</span>
        <strong>{formatIdr(position?.available_balance ?? 0)}</strong>
        <p>Current position · As of {position?.as_of ? formatDate(String(position.as_of)) : formatDate(todayIso)}</p>
      </article>
      <article>
        <span>Tracked Net Worth</span>
        <strong>{formatIdr(position?.tracked_net_worth ?? 0)}</strong>
        <p>Point-in-time backend result</p>
      </article>
      <article>
        <span>Tracked Assets</span>
        <strong>{formatIdr(position?.tracked_assets ?? 0)}</strong>
        <p>Current tracked assets</p>
      </article>
      <article>
        <span>Tracked Liabilities</span>
        <strong>{formatIdr(position?.tracked_liabilities ?? 0)}</strong>
        <p>Current tracked liabilities</p>
      </article>
    </section>
  )
}
