import type { BudgetHealth, MiniAppSummary } from './api'

/** Setup checklist derivation (19 Dec 2026).
 *
 * Everything is derived from the real summary payload — no invented
 * values, no writes. Three groups:
 * 1. Expense ceilings still missing in the NEXT planned period when
 *    one exists (that is the period Alex is setting up), otherwise
 *    the active period. Allocation/income parents never count.
 * 2. Opening balances to confirm: active IDR asset accounts whose
 *    balance is 0, opening balance is 0 and which have zero
 *    movements ever. An account that once held money (movements > 0)
 *    or was opened with a balance is never flagged, and accounts
 *    from an older payload without the fields are skipped instead
 *    of guessed. Wording is "confirm", because Rp0 may be correct.
 * 3. Expected monthly recurring obligations (PLN, XL Satu, pulsa,
 *    car installment) matched by name/account/category keywords.
 *    Only unbounded (monthly) obligations count — a one-time mark
 *    does not complete monthly setup. */

export type SetupGroup = {
  id: 'ceilings' | 'opening' | 'recurring'
  icon: string
  title: string
  detail: string
  missing: number
  done: number
  total: number
}

export type SetupState = {
  groups: SetupGroup[]
  done: number
  total: number
  left: number
  complete: boolean
  /** Stable signature of what is missing; a session dismissal only
   *  hides this exact set, new missing items resurface the card. */
  signature: string
  ceilingPeriodId: number | null
  firstMissingCeilingId: number | null
  firstMissingRecurringName: string | null
}

export const EXPECTED_RECURRING: {
  label: string; prefill: string; pattern: RegExp
}[] = [
  { label: 'PLN', prefill: 'PLN', pattern: /\bpln\b|listrik/i },
  { label: 'XL Satu', prefill: 'XL Satu', pattern: /xl\s*satu|internet|wi-?fi/i },
  { label: 'Pulsa', prefill: 'Pulsa', pattern: /pulsa/i },
  { label: 'Car installment', prefill: 'Car installment',
    pattern: /\bcar\b|mobil|cicilan|installment|angsuran/i },
]

function targetBudget(data: MiniAppSummary): BudgetHealth | null {
  const list = data.budgets && data.budgets.length > 0
    ? data.budgets : (data.budget ? [data.budget] : [])
  const planned = list
    .filter((b) => !b.period.is_current)
    .sort((a, b) => a.period.start_date.localeCompare(b.period.start_date))
  return planned[0] ?? list.find((b) => b.period.is_current) ?? list[0] ?? null
}

const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

export function deriveSetup(data: MiniAppSummary): SetupState {
  const groups: SetupGroup[] = []
  const signatureParts: string[] = []

  // 1) Ceilings ----------------------------------------------------
  const target = targetBudget(data)
  let ceilingPeriodId: number | null = null
  let firstMissingCeilingId: number | null = null
  let ceilingDone = 0
  let ceilingTotal = 0
  if (target) {
    ceilingPeriodId = target.period.id ?? null
    const expense = target.parents.filter(
      (b) => b.tx_type !== 'ALLOCATION' && b.tx_type !== 'INCOME')
    const missing = expense.filter((b) => !(b.ceiling > 0))
    firstMissingCeilingId = missing[0]?.id ?? null
    signatureParts.push(
      `ceil:${ceilingPeriodId}:${missing.map((b) => b.id).join(',')}`)
    if (missing.length > 0) {
      const kind = target.period.is_current ? 'active' : 'next'
      groups.push({
        id: 'ceilings', icon: '📊',
        title: `Set ceilings · ${kind} period`,
        detail: `${missing.map((b) => b.name).join(', ')} · `
          + `${fmtDay(target.period.start_date)} → ${fmtDay(target.period.end_date)}`,
        missing: missing.length,
        done: expense.length - missing.length,
        total: expense.length,
      })
    }
    ceilingDone = expense.length - missing.length
    ceilingTotal = expense.length
  }

  // 2) Opening balances --------------------------------------------
  const checked = data.position.asset_accounts.filter((a) =>
    a.active !== false
    && (a.currency ?? 'IDR') === 'IDR'
    && a.opening_balance !== undefined
    && a.movement_count !== undefined)
  const unconfirmed = checked.filter((a) =>
    a.balance_as_of === 0 && a.opening_balance === 0
    && a.movement_count === 0)
  signatureParts.push(
    `open:${unconfirmed.map((a) => a.account_id).join(',')}`)
  if (unconfirmed.length > 0) {
    groups.push({
      id: 'opening', icon: '🏦',
      title: 'Confirm opening balances',
      detail: `${unconfirmed.map((a) => a.name).join(', ')} · Rp0, no transactions yet`,
      missing: unconfirmed.length,
      done: checked.length - unconfirmed.length,
      total: checked.length,
    })
  }

  // 3) Expected recurring ------------------------------------------
  const monthly = (data.recurring?.items ?? []).filter(
    (i) => !i.start_date && !i.end_date)
  const missingRecurring = EXPECTED_RECURRING.filter((exp) =>
    !monthly.some((i) => exp.pattern.test(
      `${i.name} ${i.account_name ?? ''} ${i.category_name ?? ''}`)))
  signatureParts.push(
    `rec:${missingRecurring.map((e) => e.label).join(',')}`)
  if (missingRecurring.length > 0) {
    groups.push({
      id: 'recurring', icon: '🔁',
      title: 'Add monthly recurring',
      detail: missingRecurring.map((e) => e.label).join(', '),
      missing: missingRecurring.length,
      done: EXPECTED_RECURRING.length - missingRecurring.length,
      total: EXPECTED_RECURRING.length,
    })
  }

  const done = ceilingDone
    + (checked.length - unconfirmed.length)
    + (EXPECTED_RECURRING.length - missingRecurring.length)
  const total = ceilingTotal + checked.length + EXPECTED_RECURRING.length
  const left = total - done
  return {
    groups, done, total, left,
    complete: left === 0,
    signature: signatureParts.join('|'),
    ceilingPeriodId,
    firstMissingCeilingId,
    firstMissingRecurringName: missingRecurring[0]?.prefill ?? null,
  }
}
