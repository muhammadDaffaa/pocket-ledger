export type PeriodChoice = 'pay-cycle' | 'month' | 'last-month' | 'custom'

type PeriodSelectorProps = {
  choice: PeriodChoice
  customFrom: string
  customTo: string
  resolvedLabel: string
  resolvedRange: string
  onChoiceChange: (choice: PeriodChoice) => void
  onCustomFromChange: (value: string) => void
  onCustomToChange: (value: string) => void
}

export function PeriodSelector({
  choice,
  customFrom,
  customTo,
  resolvedLabel,
  resolvedRange,
  onChoiceChange,
  onCustomFromChange,
  onCustomToChange,
}: PeriodSelectorProps) {
  return (
    <section className="overview-period" aria-label="Dashboard analysis period">
      <label>
        <span>Period</span>
        <select value={choice} onChange={(event) => onChoiceChange(event.target.value as PeriodChoice)}>
          <option value="pay-cycle">This Pay Cycle</option>
          <option value="month">This Month</option>
          <option value="last-month">Last Month</option>
          <option value="custom">Custom Range</option>
        </select>
      </label>
      {choice === 'custom' && (
        <div className="overview-custom-range">
          <label>From<input type="date" value={customFrom} onChange={(event) => onCustomFromChange(event.target.value)} /></label>
          <label>To<input type="date" value={customTo} onChange={(event) => onCustomToChange(event.target.value)} /></label>
        </div>
      )}
      {resolvedRange && (
        <p><strong>{resolvedLabel}</strong> · {resolvedRange}</p>
      )}
    </section>
  )
}
