import type {
  ReimbursementClaim, SettlementResult,
} from './api'
import { idrRaw } from './privacy'

/** Wife reimbursement pure helpers (20 Dec 2026). The wife is never
 *  an account — nothing here computes or shows a wife balance.
 *  Split mirrors the backend rule; the server re-derives it and is
 *  the source of truth on write. */

export type PaymentSplit = {
  repay: number
  gift: number
  remainingAfter: number
  kind: 'invalid' | 'partial' | 'exact' | 'overpay'
}

export function splitPayment(amountPaid: number,
                             outstanding: number): PaymentSplit {
  if (!Number.isFinite(amountPaid) || amountPaid <= 0) {
    return { repay: 0, gift: 0, remainingAfter: outstanding,
             kind: 'invalid' }
  }
  const repay = Math.min(amountPaid, Math.max(0, outstanding))
  const gift = amountPaid - repay
  const remainingAfter = Math.max(0, outstanding) - repay
  return {
    repay, gift, remainingAfter,
    kind: gift > 0 ? 'overpay'
      : remainingAfter > 0 ? 'partial' : 'exact',
  }
}

export const CLAIM_STATUS_FALLBACK: Record<string, string> = {
  UNPAID: 'Unpaid',
  PARTIAL: 'Partially paid',
  PAID: 'Paid in full',
  CANCELLED: 'Cancelled',
  WAIVED: 'Waived',
}

export function claimStatusLabel(claim: ReimbursementClaim): string {
  // English label by status code first: the backend status_label
  // is Indonesian; only unknown codes fall back to it.
  return CLAIM_STATUS_FALLBACK[claim.status]
    || claim.status_label || claim.status
}

export function claimStatusClass(status: string): string {
  return `pl-reimb-chip pl-reimb-chip-${status.toLowerCase()}`
}

/** Oldest first (purchase date, then id) — backend already orders
 *  this way; re-sort defensively so the UI contract holds. */
export function sortClaimsOldestFirst(
  claims: ReimbursementClaim[],
): ReimbursementClaim[] {
  return [...claims].sort((a, b) =>
    a.purchase_date.localeCompare(b.purchase_date) || a.id - b.id)
}

export function fundingLabel(funding: string | null | undefined):
    string | null {
  switch (funding) {
    case 'wife_reimburse': return 'via wife'
    case 'wife_reimburse_repay': return 'Wife reimbursement repay'
    case 'wife_reimburse_gift': return "Gift / wife's allowance"
    default: return null
  }
}

export function isReimbursementFunding(
  funding: string | null | undefined,
): boolean {
  return fundingLabel(funding) !== null
}

/** Success popup text (remaining-balance rule): always carries the
 *  source balance after + total liquid from the server response. */
export function settlementSuccessMessage(
  result: SettlementResult, sourceName: string,
): string {
  const paid = result.settlement.amount_paid
  const head = result.gift_amount > 0
    ? `Paid in full ✓ Paid ${idrRaw(paid)} = Repay ${idrRaw(result.repay_amount)}`
      + ` + Gift ${idrRaw(result.gift_amount)}. Claim remaining ${idrRaw(result.outstanding_after)}.`
    : result.outstanding_after > 0
      ? `Partially paid ${idrRaw(paid)}. Claim remaining ${idrRaw(result.outstanding_after)}.`
      : `Paid in full ✓ Paid ${idrRaw(paid)}. Claim remaining ${idrRaw(result.outstanding_after)}.`
  const giftCeiling = result.gift_amount > 0
    ? result.gift_ceiling
      ? (result.gift_ceiling.ceiling_set
        ? ` Gift ceiling remaining ${idrRaw(result.gift_ceiling.remaining ?? 0)}.`
        : ' Gift ceiling not set.')
      : ''
    : ''
  const created = result.gift_category_created
    ? ' Category “Hadiah / uang saku istri” created.' : ''
  return `${head}${giftCeiling}${created}`
    + ` ${sourceName} balance ${idrRaw(result.source_balance_after)}.`
    + ` Total liquid ${idrRaw(result.liquid_total_after)}.`
}

export function claimCreatedMessage(
  claim: ReimbursementClaim, outstandingTotal: number | null,
  outstandingCount: number | null,
): string {
  const total = outstandingTotal !== null
    ? ` Total unpaid wife reimbursement ${idrRaw(outstandingTotal)}`
      + (outstandingCount !== null
        ? ` (${outstandingCount} claim${outstandingCount === 1 ? '' : 's'}).` : '.')
    : ` This claim remaining ${idrRaw(claim.outstanding_amount)}.`
  return `Wife reimbursement claim recorded ${idrRaw(claim.amount)}`
    + `${claim.category_name ? ` · ${claim.category_name}` : ''}`
    + ` · ${claim.purchase_date}. Expense recorded once;`
    + ` it becomes wife reimbursement debt.${total}`
}
