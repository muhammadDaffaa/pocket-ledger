import type { EditInitial } from './AddForm'
import type { CalendarTx } from './api'

/** Prefill for editing an existing transaction.
 *
 * Sign trap: an expense paid by credit card is a SOURCE movement
 * with a POSITIVE delta (the CC liability grows), so "the negative
 * movement is the source" silently fell back to the first asset
 * (BCA) when editing a CC expense — saving would have moved the
 * expense off the card onto BCA. Expense/income have exactly one
 * movement; take it regardless of sign. A repayment is a TRANSFER
 * whose liability leg is also negative (debt shrinks). */
export function editInitialFromTx(
  tx: CalendarTx, date: string,
  liabilityIds: ReadonlySet<number>, fallbackAccountId: number,
): EditInitial {
  const moves = tx.movements ?? []
  const out = moves.find((m) => m.balance_delta < 0)
  const into = moves.find((m) => m.balance_delta > 0)
  const liabilityLeg = moves.find((m) => liabilityIds.has(m.account_id))
  const type: EditInitial['type'] =
    tx.tx_type === 'TRANSFER' && liabilityLeg
      ? 'LIABILITY_REPAYMENT'
      : tx.tx_type === 'INCOME' ? 'INCOME'
      : tx.tx_type === 'TRANSFER' ? 'TRANSFER' : 'EXPENSE'
  const accountId =
    type === 'EXPENSE' ? moves[0]?.account_id
    : type === 'INCOME' ? (into ?? moves[0])?.account_id
    : type === 'LIABILITY_REPAYMENT'
      ? moves.find((m) => m.account_id !== liabilityLeg?.account_id)
          ?.account_id
      : out?.account_id
  return {
    type, amount: Math.abs(tx.amount),
    accountId: accountId ?? fallbackAccountId,
    toAccountId: type === 'LIABILITY_REPAYMENT'
      ? liabilityLeg?.account_id : into?.account_id,
    categoryId: tx.category_id ?? undefined,
    allocationCategoryId: tx.allocation_category_id ?? null,
    description: tx.raw_description ?? tx.description ?? '',
    date,
  }
}
