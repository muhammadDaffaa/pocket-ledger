export function AmountInput({
  value,
  onChange,
}: {
  value: string
  onChange: (value: string) => void
}) {
  return (
    <label className="entry-amount-field">
      <span>Amount</span>
      <div><b>Rp</b>
        <input
          inputMode="numeric"
          value={value}
          onChange={(event) => onChange(event.target.value.replace(/[^0-9]/g, ''))}
          placeholder="0"
        />
      </div>
    </label>
  )
}
