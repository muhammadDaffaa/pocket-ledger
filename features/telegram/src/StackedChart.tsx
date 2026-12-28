import type { ReactNode } from 'react'
import { idr } from './privacy'

// Shared stacked-chart pieces (chart upgrade, 28 Dec 2026).
// Technique reference only: stacked colourful monthly bars with
// rounded segments, compact legend, summary strip, dashed axes.
// No text ever sits inside a segment — values live in the tap
// tooltip, legend and data table, so labels cannot overlap at
// 320px. Month labels thin out when there are many bars.

export const CHART_COLORS = [
  'var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)',
  'var(--chart-4)', 'var(--chart-5)', 'var(--chart-6)',
]

export type StackSegment = { name: string; amount: number; color: string }
export type StackMonth = {
  key: string; label: string; shortLabel: string
  total: number; segments: StackSegment[]; isPartial?: boolean
}

export function SummaryStrip({ label, items }: {
  label: string; items: ReactNode[]
}) {
  return (
    <div className="pl-dash-strip pl-summary-strip" aria-label={label}>
      {items.map((item, i) => (
        <span className="pl-summary-item" key={i}>
          {i > 0 && <span className="sep" aria-hidden="true">|</span>}
          <span className="pl-summary-text">{item}</span>
        </span>
      ))}
    </div>
  )
}

export function StackLegend({ items }: {
  items: { name: string; color: string; detail: string }[]
}) {
  return (
    <ul className="pl-stack-legend" aria-label="Legend">
      {items.map((item) => (
        <li key={item.name} title={`${item.name} ${item.detail}`}>
          <span className="pl-stack-dot" aria-hidden="true"
            style={{ background: item.color }} />
          <span className="pl-stack-legend-name">{item.name}</span>
          <span className="pl-stack-legend-detail">{item.detail}</span>
        </li>
      ))}
    </ul>
  )
}

export function StackedMonthlyBars({ months, selected, onSelect,
                                     ariaLabel }: {
  months: StackMonth[]
  selected: number | null
  onSelect: (index: number) => void
  ariaLabel: string
}) {
  const max = Math.max(1, ...months.map((m) => m.total))
  // Thin month labels so they never collide: every bar up to 6,
  // every 2nd up to 12, every 3rd beyond; last always labelled.
  const every = months.length <= 6 ? 1 : months.length <= 12 ? 2 : 3
  const labelled = new Set<number>()
  for (let i = 0; i < months.length; i += every) labelled.add(i)
  const last = months.length - 1
  if (last >= 0 && !labelled.has(last)) {
    // Last month always labelled; drop the nearest earlier label
    // when it would sit in the adjacent column (Nov/Dec touch).
    for (let i = last - 1; i > last - every && i >= 0; i--) {
      labelled.delete(i)
    }
    labelled.add(last)
  }
  return (
    <div className="pl-stack-chart" role="group" aria-label={ariaLabel}>
      <div className="pl-stack-plot" aria-hidden="true">
        <span className="pl-stack-grid" style={{ top: '0%' }} />
        <span className="pl-stack-grid" style={{ top: '50%' }} />
        <span className="pl-stack-grid" style={{ top: '100%' }} />
      </div>
      {months.map((month, i) => {
        const heightPct = month.total > 0
          ? Math.max(4, (month.total / max) * 100) : 0
        const detail = month.segments
          .filter((s) => s.amount > 0)
          .map((s) => `${s.name} ${idr(s.amount)}`).join(', ')
        return (
          <button type="button" key={month.key}
            className={`pl-stack-col${selected === i ? ' is-selected' : ''}`}
            aria-pressed={selected === i}
            aria-label={`${month.label}${month.isPartial ? ' (so far)' : ''}: total ${idr(month.total)}${detail ? `. ${detail}` : ''}`}
            title={`${month.label}: ${idr(month.total)}`}
            onClick={() => onSelect(i)}>
            <span className="pl-stack-barwrap">
              {month.total > 0 ? (
                <span className="pl-stack-bar"
                  style={{ height: `${heightPct}%` }}>
                  {month.segments.filter((s) => s.amount > 0)
                    .map((s) => (
                      <span key={s.name} className="pl-stack-seg"
                        style={{
                          background: s.color,
                          height: `${Math.max(3, (s.amount / month.total) * 100)}%`,
                        }} />
                    ))}
                </span>
              ) : (
                <span className="pl-stack-empty" aria-hidden="true" />
              )}
            </span>
            <span className="pl-stack-month" aria-hidden="true">
              {labelled.has(i)
                ? `${month.shortLabel}${month.isPartial ? '*' : ''}`
                : ' '}
            </span>
          </button>
        )
      })}
    </div>
  )
}

/** One horizontal stacked bar (allocation / composition share).
 *  Segment widths are exact shares; names/values go in the
 *  legend below, never inside a segment. */
export function HorizontalStack({ segments, ariaLabel }: {
  segments: StackSegment[]; ariaLabel: string
}) {
  const total = segments.reduce((a, s) => a + Math.max(0, s.amount), 0)
  if (total <= 0) return null
  return (
    <div className="pl-hstack" role="img" aria-label={ariaLabel}>
      {segments.filter((s) => s.amount > 0).map((s) => (
        <div key={s.name}
          style={{ width: `${(s.amount / total) * 100}%`,
                   background: s.color }}
          title={`${s.name} ${idr(s.amount)}`} />
      ))}
    </div>
  )
}

/** Group segments beyond the top N into one "Other" segment,
 *  preserving the total exactly. Input order = rank order. */
export function groupTopSegments(
  segments: { name: string; amount: number }[], top = 5,
): StackSegment[] {
  const ranked = segments.filter((s) => s.amount > 0)
  const named = ranked.slice(0, top)
    .filter((s) => s.name !== 'Other')
  const rest = ranked.filter((s) => !named.includes(s))
  const out: StackSegment[] = named.map((s, i) => ({
    ...s, color: CHART_COLORS[i % CHART_COLORS.length],
  }))
  const other = rest.reduce((a, s) => a + s.amount, 0)
  if (other > 0) {
    out.push({ name: 'Other', amount: other,
               color: CHART_COLORS[5] })
  }
  return out
}
