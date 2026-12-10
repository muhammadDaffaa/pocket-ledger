import type { AccountResponse } from '../../types/api'
import { formatIdr } from '../../utils/format'

export function AccountRow({
  account,
  onToggle,
  onDelete,
}: {
  account: AccountResponse
  onToggle: (active: boolean) => void
  onDelete: () => void
}) {
  return (
    <article className="config-row">
      <div>
        <strong>{account.name}</strong>
        <span>{account.kind} · {account.subtype}</span>
        {account.is_reserved && <span>Savings Account</span>}
      </div>
      <dl>
        <div><dt>Current balance</dt><dd>{formatIdr(account.current_balance ?? account.opening_balance)}</dd></div>
        <div><dt>Opening balance</dt><dd>{formatIdr(account.opening_balance)}</dd></div>
      </dl>
      <label className="config-toggle">
        <input type="checkbox" checked={account.active} onChange={(event) => onToggle(event.target.checked)} />
        Active
      </label>
      <button type="button" className="config-delete" onClick={onDelete}>Delete</button>
    </article>
  )
}
