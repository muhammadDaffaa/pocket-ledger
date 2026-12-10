export type AddMode = 'EXPENSE' | 'INCOME' | 'TRANSFER'

export function TypeSelector({
  mode,
  onChange,
}: {
  mode: AddMode
  onChange: (mode: AddMode) => void
}) {
  return (
    <fieldset className="entry-mode-selector">
      <legend>Transaction type</legend>
      {(['EXPENSE', 'INCOME', 'TRANSFER'] as AddMode[]).map((type) => (
        <button
          key={type}
          type="button"
          className={`entry-mode entry-mode-${type.toLowerCase()} ${mode === type ? 'entry-mode-active' : ''}`}
          aria-pressed={mode === type}
          onClick={() => onChange(type)}
        >
          {type === 'EXPENSE' ? 'Expense' : type === 'INCOME' ? 'Income' : 'Transfer'}
        </button>
      ))}
    </fieldset>
  )
}
