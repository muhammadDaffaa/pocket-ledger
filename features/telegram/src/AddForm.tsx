import { useEffect, useMemo, useRef, useState } from 'react'
import { createReimbursementClaim, createTransaction, getFormData, listReimbursementClaims, type FormData, type MiniAppSummary } from './api'
import { claimCreatedMessage } from './reimbursement'
import { useToast } from './toast'
import { idr, idrRaw, signedIdr } from './privacy'
import { Bar, BrandLogo, Button, Pill, Sheet } from './components'
import { Icon } from './components/icons'
import { fmtDate } from './ui-shared'
import { CategoryChip } from './category-visual'

export type EditInitial = {
  type: 'EXPENSE' | 'INCOME' | 'TRANSFER' | 'LIABILITY_REPAYMENT'
  amount: number
  accountId: number; toAccountId?: number; categoryId?: number
  allocationCategoryId?: number | null
  description?: string; date?: string
  recurringObligationId?: number; recurringDueDate?: string
  recurringNominal?: number; recurringRemaining?: number
  prefill?: boolean
}

type TxType = 'EXPENSE' | 'INCOME' | 'TRANSFER' | 'LIABILITY_REPAYMENT'
type QueueItem = {
  localId: string; type: TxType; amount: number
  accountId: number; accountName: string
  toAccountId: number | null; toAccountName: string | null
  categoryId: number | null; categoryName: string | null
  allocationCategoryId: number | null; allocationName: string | null
  recurringObligationId: number | null; recurringDueDate: string | null
  recurringSettles: boolean; recurringNominal: number | null
  // Wife-fronted expense: no account moves at purchase; the amount
  // becomes a reimbursement payable instead (wife is never an
  // account, her balance is never tracked or shown).
  wifeReimburse: boolean
  parentCategoryId: number | null
  budgetPeriodId: number | null; budgetPeriodLabel: string | null
  description: string; date: string; key: string
}

// Display balances masked via privacy.ts. idrRaw only for the
// amount Alex typed/queued/confirms and transient toasts/results.
const signed = signedIdr
const newKey = () => crypto.randomUUID().replaceAll('-', '')
/** Today in Asia/Jakarta (yyyy-mm-dd), not UTC — a claim entered
 * after midnight WIB must default to the Jakarta date. */
export const jakartaTodayIso = () => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date())
const chip = (t: TxType) =>
  t === 'EXPENSE' ? 'Expense' : t === 'INCOME' ? 'Income'
  : t === 'TRANSFER' ? 'Transfer' : 'Repay debt'

export default function AddForm({ initData, accounts, liabilities = [], balance, netWorth, budgetParents, onDone, initial, onSaved }: {
  initData: string
  accounts: MiniAppSummary['position']['asset_accounts']
  liabilities?: MiniAppSummary['position']['liability_accounts']
  balance: number
  netWorth?: number
  budgetParents: NonNullable<MiniAppSummary['budget']>['parents']
  onDone: () => void
  initial?: EditInitial
  onSaved?: (newId: number) => Promise<void>
}) {
  const toast = useToast()
  const [form, setForm] = useState<FormData | null>(null)
  const [type, setType] = useState<TxType>(initial?.type ?? 'EXPENSE')
  const [amount, setAmount] = useState(initial?.amount ? String(initial.amount) : '')
  const [account, setAccount] = useState(initial?.accountId ?? accounts[0]?.account_id ?? 0)
  const [toAccount, setToAccount] = useState(initial?.toAccountId ?? accounts[1]?.account_id ?? 0)
  const [liability, setLiability] = useState(
    initial?.type === 'LIABILITY_REPAYMENT' && initial.toAccountId
      ? initial.toAccountId
      : liabilities[0]?.account_id ?? 0)
  // Allocation intent tag (transfer / repayment only). The
  // destination account's default suggestion pre-selects it;
  // the user can change or clear it before saving. Editing an
  // existing transaction starts from its stored tag, untouched
  // by suggestions.
  const [allocation, setAllocation] = useState<number | null>(
    initial?.allocationCategoryId ?? null)
  const [allocationTouched, setAllocationTouched] = useState(
    Boolean(initial?.amount))
  const [category, setCategory] = useState(initial?.categoryId ?? 0)
  const [desc, setDesc] = useState(initial?.description ?? '')
  const [date, setDate] = useState(initial?.date ?? jakartaTodayIso())
  const [busy, setBusy] = useState(false)
  const [loadMsg, setLoadMsg] = useState('')
  const [queue, setQueue] = useState<QueueItem[]>([])
  const [periodId, setPeriodId] = useState<number | null>(null)
  const [periodManual, setPeriodManual] = useState(false)
  const [results, setResults] = useState<string[]>([])
  // P0 phase 3: explicit confirmation card before any write, and
  // system-defaulted fields flagged until the user touches them.
  const [confirming, setConfirming] = useState<'single' | 'queue' | null>(null)
  const [cancelQueueOpen, setCancelQueueOpen] = useState(false)
  const [paySource, setPaySource] = useState<'account' | 'wife'>('account')
  // Bill pay draft: actual amount/date are editable; marking paid
  // in full settles the occurrence even when actual < nominal
  // (early/cheaper). Uncheck for a genuine partial payment.
  const [settlesBill, setSettlesBill] = useState(
    Boolean(initial?.recurringObligationId))
  const [touched, setTouched] = useState<Record<string, boolean>>({})
  // Tambah v3: Paid with/tanggal/periode di "Lainnya" collapsible.
  const [lainnyaOpen, setLainnyaOpen] = useState(
    Boolean(initial?.amount))
  const mark = (k: string) => setTouched((t) => ({ ...t, [k]: true }))
  const keyRef = useRef(newKey())
  const editing = Boolean(initial?.amount) && !initial?.prefill
  const wifeMode = type === 'EXPENSE' && paySource === 'wife' && !editing
  // Expense can be paid by credit card: the CC liability grows
  // instead of an asset shrinking (backend create_expense already
  // signs liability sources +amount). Other liabilities (car loan
  // etc.) are not payment sources, so they stay out of the picker.
  const creditCards = liabilities.filter(
    (l) => l.subtype === 'CREDIT_CARD' && l.active !== false)
  const isCreditCard = (id: number) =>
    creditCards.some((l) => l.account_id === id)

  const loadForm = () => { setLoadMsg(''); getFormData(initData).then(setForm).catch((e) => { const m = e instanceof Error ? e.message : String(e); setLoadMsg(m); toast.error(`Failed to load the transaction form: ${m}. Tap Retry.`) }) }
  useEffect(loadForm, [initData]) // eslint-disable-line
  const rawCats = (form?.categories ?? []).filter((c) => c.tx_type === type && c.active !== false)
  const catLabel = (c: (typeof rawCats)[number]) => {
    if (!c.parent_category_id) return c.name
    const parent = rawCats.find((x) => x.id === c.parent_category_id)
    return parent ? `${parent.name} › ${c.name}` : c.name
  }
  const cats = [...rawCats].sort((a, b) =>
    catLabel(a).localeCompare(catLabel(b)) || a.id - b.id)
  const parentCats = cats.filter((c) => !c.parent_category_id)
  const selectedCat = cats.find((c) => c.id === category)
  const parentId = selectedCat?.parent_category_id
    ?? selectedCat?.id ?? parentCats[0]?.id ?? 0
  const subCats = cats.filter((c) => c.parent_category_id === parentId)
  useEffect(() => { if (cats.length && !cats.some((c) => c.id === category)) setCategory(cats[0].id) }, [type, form]) // eslint-disable-line

  // Allocation picker: ONLY allocation-type categories incl.
  // subcategories (e.g. Transport › Car Installment). Expense
  // form never lists them (cats above filter by tx_type).
  const allCats = (form?.categories ?? []).filter((c) => c.active !== false)
  const allocLabel = (c: (typeof allCats)[number]) => {
    if (!c.parent_category_id) return c.name
    const parent = allCats.find((x) => x.id === c.parent_category_id)
    return parent ? `${parent.name} › ${c.name}` : c.name
  }
  const allocCats = allCats
    .filter((c) => c.tx_type === 'ALLOCATION')
    .sort((a, b) => allocLabel(a).localeCompare(allocLabel(b)) || a.id - b.id)
  const destinationId = type === 'TRANSFER' ? toAccount
    : type === 'LIABILITY_REPAYMENT' ? liability : null
  const suggestedAllocationId = destinationId === null ? null
    : (allocCats.find((c) =>
        (c.suggested_accounts ?? c.linked_accounts ?? [])
          .some((a) => a.id === destinationId))?.id ?? null)
  useEffect(() => {
    if (!allocationTouched) setAllocation(suggestedAllocationId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [suggestedAllocationId, allocationTouched, form])

  const periods = form?.budget_periods ?? []
  const periodLabel = (id: number | null) => {
    const w = periods.find((x) => x.id === id)
    return w ? `${fmtDate(w.start_date)} → ${fmtDate(w.end_date)}${w.is_current ? ' (active)' : ''}` : null
  }
  useEffect(() => {
    if (!periods.length || periodManual) return
    const covering = periods.find((w) => w.start_date <= date && date <= w.end_date)
    setPeriodId(covering?.id ?? form?.budget_period_id ?? periods[periods.length - 1].id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form, date, periodManual])

  const amt = Number(amount.replace(/\D/g, '')) || 0

  function draftItem(): QueueItem | null {
    if (!amt) return null
    const acc = accounts.find((a) => a.account_id === account)
      ?? liabilities.find((a) => a.account_id === account)
    const to = type === 'LIABILITY_REPAYMENT'
      ? liabilities.find((a) => a.account_id === liability)
      : accounts.find((a) => a.account_id === toAccount)
    const cat = cats.find((c) => c.id === category)
    return {
      localId: newKey(), type, amount: amt,
      wifeReimburse: wifeMode,
      accountId: wifeMode ? 0 : account,
      accountName: wifeMode ? "Wife's money (reimbursement)"
        : (acc?.name ?? `#${account}`),
      toAccountId: type === 'TRANSFER' ? toAccount
        : type === 'LIABILITY_REPAYMENT' ? liability : null,
      toAccountName: (type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT')
        ? (to?.name ?? null) : null,
      categoryId: (type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT') ? null : category,
      categoryName: (type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT') ? null : (cat ? catLabel(cat) : null),
      allocationCategoryId: (type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT')
        ? allocation : null,
      allocationName: (type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT')
        ? (allocCats.find((c) => c.id === allocation)
            ? allocLabel(allocCats.find((c) => c.id === allocation)!)
            : null)
        : null,
      parentCategoryId: type === 'EXPENSE'
        ? (cat?.parent_category_id ?? cat?.id ?? null) : null,
      budgetPeriodId: type === 'EXPENSE' ? periodId : null,
      budgetPeriodLabel: type === 'EXPENSE' ? periodLabel(periodId) : null,
      description: desc.trim(), date, key: newKey(),
      recurringObligationId: initial?.recurringObligationId ?? null,
      recurringDueDate: initial?.recurringDueDate ?? null,
      recurringSettles: Boolean(initial?.recurringObligationId)
        && settlesBill,
      recurringNominal: initial?.recurringNominal ?? null,
    }
  }

  function validate(item: QueueItem | null): string {
    if (!item) return 'Enter an amount first, then save again. Nothing was saved.'
    if (item.amount > 999_999_999_999) return 'Amount too large — max Rp999.999.999.999'
    if (!item.accountId && !item.wifeReimburse) return 'Pick an account first. Nothing was saved.'
    if (item.type === 'TRANSFER' && (!item.toAccountId || item.toAccountId === item.accountId))
      return 'Transfer must go to a different account. Pick a different destination account. Nothing was saved.'
    if (item.type === 'LIABILITY_REPAYMENT' && !item.toAccountId)
      return 'Pick the liability to repay first. Nothing was saved.'
    if (item.type !== 'TRANSFER' && item.type !== 'LIABILITY_REPAYMENT' && !item.categoryId)
      return 'Pick a category first. Nothing was saved.'
    return ''
  }

  function addToQueue() {
    const item = draftItem()
    const err = validate(item)
    if (err || !item) { toast.error(err); return }
    setQueue((q) => [...q, item])
    setAmount(''); setDesc(''); setResults([])
    setAllocationTouched(false)
    toast.info(`Added to queue: ${chip(item.type)} ${idrRaw(item.amount)}${item.categoryName ? ` · ${item.categoryName}` : ''}. Tap Save all to record it.`)
  }

  function editQueueItem(it: QueueItem) {
    // Rollback: pull item out of queue back into the form for editing.
    setQueue((q) => q.filter((x) => x.localId !== it.localId))
    setType(it.type); setAmount(String(it.amount)); setAccount(it.accountId)
    if (it.toAccountId && it.type === 'LIABILITY_REPAYMENT') setLiability(it.toAccountId)
    else if (it.toAccountId) setToAccount(it.toAccountId)
    if (it.categoryId) setCategory(it.categoryId)
    setAllocation(it.allocationCategoryId)
    setAllocationTouched(true)
    setDesc(it.description); setDate(it.date)
    if (it.budgetPeriodId) { setPeriodId(it.budgetPeriodId); setPeriodManual(true) } toast.info('Back in form — edit, then Add to queue.')
  }

  const impactItems = queue.length > 0 ? queue : (draftItem() ? [draftItem()!] : [])
  const impact = useMemo(() => {
    const perAccount = new Map<number, number>()
    const perLiability = new Map<number, number>()
    const perBudget = new Map<number, number>()
    let total = 0
    for (const it of impactItems) {
      if (it.type === 'EXPENSE') {
        if (!it.wifeReimburse) {
          if (liabilities.some((l) => l.account_id === it.accountId)) {
            // Paid by credit card: debt grows, asset balance stays.
            perLiability.set(it.accountId,
              (perLiability.get(it.accountId) ?? 0) + it.amount)
          } else {
            perAccount.set(it.accountId, (perAccount.get(it.accountId) ?? 0) - it.amount)
            total -= it.amount
          }
        }
        if (it.parentCategoryId && (it.budgetPeriodId === null || it.budgetPeriodId === form?.budget_period_id))
          perBudget.set(it.parentCategoryId, (perBudget.get(it.parentCategoryId) ?? 0) + it.amount)
      } else if (it.type === 'INCOME') {
        perAccount.set(it.accountId, (perAccount.get(it.accountId) ?? 0) + it.amount)
        total += it.amount
      } else if (it.type === 'LIABILITY_REPAYMENT') {
        perAccount.set(it.accountId, (perAccount.get(it.accountId) ?? 0) - it.amount)
        total -= it.amount
        if (it.toAccountId)
          perLiability.set(it.toAccountId, (perLiability.get(it.toAccountId) ?? 0) - it.amount)
      } else {
        perAccount.set(it.accountId, (perAccount.get(it.accountId) ?? 0) - it.amount)
        if (it.toAccountId)
          perAccount.set(it.toAccountId, (perAccount.get(it.toAccountId) ?? 0) + it.amount)
      }
    }
    const perAllocation = new Map<string, number>()
    for (const it of impactItems) {
      if (it.allocationCategoryId && it.allocationName) {
        // Mirror backend sign rule: tagged withdrawal out of a
        // suggestion account un-fills.
        const sourceSuggests = allocCats.some((c) =>
          c.id === it.allocationCategoryId
          && (c.suggested_accounts ?? c.linked_accounts ?? [])
            .some((a) => a.id === it.accountId))
        const destSuggests = allocCats.some((c) =>
          c.id === it.allocationCategoryId
          && (c.suggested_accounts ?? c.linked_accounts ?? [])
            .some((a) => a.id === it.toAccountId))
        const signedAmount = sourceSuggests && !destSuggests
          ? -it.amount : it.amount
        perAllocation.set(it.allocationName,
          (perAllocation.get(it.allocationName) ?? 0) + signedAmount)
      }
    }
    return { perAccount, perLiability, perBudget, perAllocation, total }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queue, amount, type, account, toAccount, liability, category, allocation, desc, date, form, periodId, paySource])

  async function postItem(it: QueueItem) {
    return createTransaction(initData, {
      tx_type: it.type, amount: it.amount, account_id: it.accountId,
      to_account_id: it.toAccountId, category_id: it.categoryId,
      allocation_category_id: it.allocationCategoryId,
      recurring_obligation_id: it.recurringObligationId,
      recurring_due_date: it.recurringDueDate,
      recurring_settles: it.recurringSettles,
      description: it.description || null, tx_date: it.date,
      budget_period_id: it.budgetPeriodId,
      idempotency_key: it.key,
    })
  }

  function requestSingle() {
    const item = draftItem()
    const err = validate(item)
    if (err || !item) { toast.error(err); return }
    setConfirming('single')
  }

  async function submitSingle() {
    const item = draftItem()
    const err = validate(item)
    if (err || !item) { toast.error(err); return }
    setBusy(true); setResults([])
    try {
      if (item.wifeReimburse) {
        const claim = await createReimbursementClaim(initData, {
          amount: item.amount, purchase_date: item.date,
          category_id: item.categoryId ?? 0,
          description: item.description || null,
          idempotency_key: keyRef.current,
        })
        let outstandingTotal: number | null = null
        let outstandingCount: number | null = null
        try {
          const list = await listReimbursementClaims(
            initData, { outstandingOnly: true })
          outstandingTotal = list.outstanding_total
          outstandingCount = list.outstanding_count
        } catch { /* claim itself saved; total is best-effort */ }
        toast.success(claimCreatedMessage(
          claim, outstandingTotal, outstandingCount))
        if (claim.duplicate_warning) {
          toast.info('A similar claim already exists (same amount + date)'
            + ` (claim #${claim.duplicate_warning.claim_ids.join(', #')}).`
            + 'The new claim is still recorded — cancel one from'
            + ' the Wife reimbursement list if it is a duplicate.')
        }
        keyRef.current = newKey()
        setConfirming(null)
        setAmount(''); setDesc('')
        onDone()
        return
      }
      const r = await postItem({ ...item, key: keyRef.current })
      if (onSaved) await onSaved(r.id)
      toast.success(`${editing ? 'Edit saved as transaction' : 'Transaction saved'} #${r.id}: ${chip(item.type)} ${idrRaw(item.amount)}${item.categoryName ? ` · ${item.categoryName}` : ''}${item.allocationName ? ` ·  ${item.allocationName}` : ''} via ${item.accountName}${item.description ? ` · ${item.description}` : ''}. Balance after ${idrRaw(balanceAfter)}.`)
      keyRef.current = newKey()
      setConfirming(null)
      setAmount(''); setDesc('')
      onDone()
    } catch (e) {
      toast.error(item.wifeReimburse
        ? `Failed to record wife reimbursement claim ${idrRaw(item.amount)}: ${e instanceof Error ? e.message : 'unknown error'} Nothing has been saved yet — your input is kept, fix it and tap Confirm again.`
        : `Failed to save ${chip(item.type)} ${idrRaw(item.amount)}: ${e instanceof Error ? e.message : 'unknown error'} Your input is kept — fix it and tap Save again.`)
    } finally { setBusy(false) }
  }

  async function saveAll() {
    if (!queue.length) return
    setBusy(true); setResults([])
    const done: string[] = []
    const failed: QueueItem[] = []
    for (const it of queue) {
      try {
        const r = await postItem(it)
        done.push(` ${chip(it.type)} ${idrRaw(it.amount)}${it.description ? ` · ${it.description}` : ''} → #${r.id}`)
      } catch (e) {
        failed.push(it)
        done.push(` ${chip(it.type)} ${idrRaw(it.amount)}${it.description ? ` · ${it.description}` : ''} — ${e instanceof Error ? e.message  : 'failed'}`)
      }
    }
    setQueue(failed)
    if (failed.length === 0) setConfirming(null)
    setResults(done)
    setBusy(false)
    if (failed.length === 0) {
      toast.success(`All ${done.length} queued transaction${done.length === 1 ? '' : 's'} saved. Details are listed below.`)
    } else {
      toast.error(`${failed.length} of ${done.length} queued transactions FAILED and stayed in the queue — see the  lines below for the reason, fix them, then tap Save all again. The  ones are already saved, do not re-enter them.`)
    }
    onDone()
  }

  if (!form) return loadMsg
    ? (<div className="pl-state pl-state-error" role="alert"><p>{loadMsg}</p>
        <Button variant="secondary" onClick={loadForm}>↻ Try again</Button></div>)
    : <div className="pl-state" role="status" aria-busy="true">Loading form…</div>
  if (!form.writes_enabled) return <div className="pl-state" role="status"> Writes are disabled in this environment.</div>

  const balanceAfter = balance + impact.total
  return (
    <div className="pl-card pl-form v3-add">
      <h2 className="pl-form-title">{editing ? 'Edit transaction' : 'Add transaction'}</h2>
      <div className="pl-seg pl-type-seg" role="group" aria-label="Transaction type">
        {(['EXPENSE', 'INCOME', 'TRANSFER',
           ...(liabilities.length > 0 ? ['LIABILITY_REPAYMENT'] as const : [])] as const).map((t) => (
          <button key={t} type="button" aria-pressed={type === t}
            className={type === t ? 'on' : ''}
            onClick={() => { setType(t); setTouched((x) => ({ ...x, category: false }))
              // CC is an expense-only source; leaving Expense with a
              // CC picked would post income/transfer/repay from debt.
              if (t !== 'EXPENSE' && isCreditCard(account))
                setAccount(accounts[0]?.account_id ?? 0) }}>{chip(t)}</button>
        ))}
      </div>
      <label className="pl-field">Amount (Rp){amt > 0 && <span className="pl-amt-preview">{idrRaw(amt)}</span>}
        <input className="pl-amount-input" inputMode="numeric" value={amount}
          onChange={(e) => setAmount(e.target.value.replace(/\D/g, "").slice(0, 12))} placeholder="Rp 0" /></label>
      {initial?.recurringObligationId && initial.recurringDueDate && (
        <div className="pl-impact" aria-label="Bill payment">
          <div className="pl-row">
            <span>Bill due {fmtDate(initial.recurringDueDate)}</span>
            <strong>{initial.recurringNominal
              ? `nominal ${idrRaw(initial.recurringNominal)}` : ''}</strong>
          </div>
          <p className="pl-muted pl-hint">
            Enter the actual amount and payment date below. Paying
            before the due date is fine.
            {amt > 0 && initial.recurringNominal
              && amt < initial.recurringNominal
              ? ` Cheaper by ${idrRaw(initial.recurringNominal - amt)}`
                + ' vs nominal.'
              : ''}
          </p>
          <label className="pl-check-row">
            <input type="checkbox" checked={settlesBill}
              onChange={(e) => setSettlesBill(e.target.checked)} />
            <span className="pl-name">Mark this bill as paid in full
              <small className="pl-muted"> Uncheck only for a partial
                payment — the rest stays due.</small></span>
          </label>
        </div>
      )}
      {type === 'TRANSFER' ? (
        <label className="pl-field">To account
          <select value={toAccount} onChange={(e) => { setToAccount(Number(e.target.value)); setAllocationTouched(false); mark('destination') }}>
            {accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.name} · {idr(a.balance_as_of)}</option>)}
          </select></label>
      ) : type === 'LIABILITY_REPAYMENT' ? (
        <label className="pl-field">Debt to repay
          <select value={liability} onChange={(e) => { setLiability(Number(e.target.value)); setAllocationTouched(false); mark('destination') }}>
            {liabilities.map((a) => <option key={a.account_id} value={a.account_id}>{a.name} · debt {idr(a.balance_as_of)}</option>)}
          </select></label>
      ) : (
        <>
          {parentCats.length > 0 && (
            <div className="qw-cat-grid" role="group"
              aria-label="Category quick pick">
              {parentCats.map((c) => (
                <button key={c.id} type="button"
                  className={parentId === c.id ? 'on' : ''}
                  aria-pressed={parentId === c.id}
                  onClick={() => {
                    const firstSub = cats.find(
                      (x) => x.parent_category_id === c.id)
                    setCategory(firstSub?.id ?? c.id); mark('category')
                  }}>
                  <CategoryChip name={c.name} size={40} />
                  <span>{c.name}</span>
                </button>
              ))}
            </div>)}
          <label className="pl-field">Category
            <select aria-label="Category" value={parentId}
              onChange={(e) => {
                const pid = Number(e.target.value)
                const firstSub = cats.find(
                  (c) => c.parent_category_id === pid)
                setCategory(firstSub?.id ?? pid); mark('category')
              }}>
              {parentCats.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select></label>
          {subCats.length > 0 && (
            <label className="pl-field">Subcategory
              <select aria-label="Subcategory"
                value={selectedCat?.parent_category_id ? category : ''}
                onChange={(e) => {
                  setCategory(e.target.value
                    ? Number(e.target.value) : parentId)
                  mark('category')
                }}>
                <option value="">— {parentCats.find(
                  (c) => c.id === parentId)?.name ?? 'Parent'} only —</option>
                {subCats.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select></label>
          )}
        </>
      )}
      {(type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT') && (
        <label className="pl-field">Allocation (optional)
          <select aria-label="Allocation" value={allocation ?? ''}
            onChange={(e) => {
              setAllocation(e.target.value ? Number(e.target.value) : null)
              setAllocationTouched(true)
            }}>
            <option value="">— none —</option>
            {allocCats.map((c) => (
              <option key={c.id} value={c.id}>{allocLabel(c)}</option>
            ))}
          </select>
          <small className="pl-muted">
            {allocation !== null && allocation === suggestedAllocationId
              ? 'Default suggestion for this destination — feel free to change or clear it.'
              : 'It fills the allocation. It is not an expense.'}
          </small>
        </label>
      )}
      {!wifeMode && (
      <label className="pl-field">{type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT' ? 'From account' : 'Account'}
        <select value={account} onChange={(e) => { setAccount(Number(e.target.value)); mark('account') }}>
          {accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.name} · {idr(a.balance_as_of)}</option>)}
          {type === 'EXPENSE' && creditCards.map((a) => (
            <option key={a.account_id} value={a.account_id}>{a.name} · debt {idr(a.balance_as_of)}</option>))}
        </select></label>
      )}
      <label className="pl-field">Note<input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="Optional" /></label>
      <label className="pl-field">Date<input type="date" value={date} max={jakartaTodayIso()}
        min={(() => { const d = new Date(); d.setMonth(d.getMonth() - 2); return d.toISOString().slice(0, 10) })()}
        onChange={(e) => { setDate(e.target.value); mark('date') }} /></label>
      <div className="v3-lainnya">
        <button type="button" className="v3-lainnya-btn"
          aria-expanded={lainnyaOpen}
          onClick={() => setLainnyaOpen((v) => !v)}>
          <span>More</span>
          <span aria-hidden="true">{lainnyaOpen ? '▾' : '›'}</span>
        </button>
        {lainnyaOpen && (
        <div className="v3-lainnya-body">
      {type === 'EXPENSE' && !editing && !initial?.recurringObligationId && (
        <label className="pl-field">Paid with
          <select aria-label="Paid with" value={paySource}
            onChange={(e) => setPaySource(
              e.target.value === 'wife' ? 'wife' : 'account')}>
            <option value="account">My account / shared / credit card</option>
            <option value="wife">Wife's money (reimbursement)</option>
          </select>
          {wifeMode && (
            <small className="pl-muted">
              Your wife fronts the money — the expense is recorded
              now and becomes wife reimbursement debt. Her balance
              is not tracked.</small>)}
        </label>
      )}
      {type === 'EXPENSE' && !wifeMode && periods.length > 0 && (
        <label className="pl-field">Budget period
          <select value={periodId ?? ''} onChange={(e) => { setPeriodId(Number(e.target.value)); setPeriodManual(true) }}>
            {periods.map((w) => (
              <option key={w.id} value={w.id}>{fmtDate(w.start_date)} → {fmtDate(w.end_date)}{w.is_current ? ' (active)' : ''}</option>
            ))}
          </select>
          <small className="pl-muted">{periodManual
            ? 'The date must fall within this period.'
            : 'Automatic from the date.'}</small>
        </label>
      )}
        </div>
        )}
      </div>

      {!editing && !confirming && !wifeMode && (
        <Button variant="secondary" className="pl-btn-full" disabled={busy} onClick={addToQueue}>
           Add to queue{queue.length > 0 ? ` (${queue.length} in queue)` : ''}
        </Button>
      )}

      {queue.length > 0 && (
        <div className="pl-queue">
          <h3> Queue ({queue.length})</h3>
          <Button variant="secondary" className="pl-btn-full" disabled={busy}
            onClick={() => setCancelQueueOpen(true)}>
             Cancel queue
          </Button>
          {queue.map((it) => (
            <div className="pl-row pl-queue-row" key={it.localId}>
              <BrandLogo name={it.accountName} size={32} decorative />
              <span className="pl-row-main"><span><Pill tone={it.type === 'EXPENSE' ? 'neg' : it.type === 'INCOME' ? 'pos' : 'accent'}>{chip(it.type)}</Pill>{' '}
                {it.description || it.categoryName || it.toAccountName || ''}
                <small className="pl-row-sub">{it.accountName}
                  {it.toAccountName ? ` → ${it.toAccountName}` : ''}
                  {it.categoryName ? ` · ${it.categoryName}` : ''}
                  {it.allocationName ? ` ·  ${it.allocationName}` : ''} · {fmtDate(it.date)}
                  {it.budgetPeriodLabel ? ` ·  ${it.budgetPeriodLabel}` : ''}</small></span></span>
              <span className="pl-row-actions"><strong>{idrRaw(it.amount)}</strong>
                <button type="button" className="pl-icon-btn" aria-label="Edit queued item" title="Edit"
                  onClick={() => editQueueItem(it)}><Icon name="pencil" size={18} /></button>
                <button type="button" className="pl-icon-btn" aria-label="Remove from queue"
                  onClick={() => { setQueue((q) => q.filter((x) => x.localId !== it.localId)); toast.info(`Removed from queue: ${chip(it.type)} ${idrRaw(it.amount)}. It was not saved.`) }}><Icon name="x" size={18} /></button></span>
            </div>
          ))}
        </div>
      )}

      {impactItems.length > 0 && (
        <div className="pl-impact">
          <h3> Impact preview{queue.length > 0 ? ` — ${queue.length} transactions` : ''}</h3>
          <div className="pl-row">
            <span>Total balance</span>
            <strong><span className="pl-impact-before">{idr(balance)}</span>
              {' '}<span className="pl-impact-arrow" aria-hidden="true">→</span>{' '}
              <span className={`pl-impact-after ${balanceAfter < 0 ? 'pl-neg' : 'pl-pos'}`}>{idr(balanceAfter)}</span>
              {' '}({signed(impact.total)})</strong>
          </div>
          {impactItems.some((it) => it.wifeReimburse) && (
            <div className="pl-row">
              <span> Wife reimbursement debt</span>
              <strong>+{idrRaw(impactItems
                .filter((it) => it.wifeReimburse)
                .reduce((a, it) => a + it.amount, 0))} (account balance unchanged)</strong>
            </div>
          )}
          {[...impact.perAccount.entries()].map(([accId, delta]) => {
            const acc = accounts.find((a) => a.account_id === accId)
            if (!acc) return null
            const after = acc.balance_as_of + delta
            return (
              <div className="pl-row" key={accId}>
                <span className="pl-impact-name"><BrandLogo name={acc.name} size={28} decorative /> {acc.name}</span>
                <span><span className="pl-impact-before">{idr(acc.balance_as_of)}</span>
                  {' '}<span className="pl-impact-arrow" aria-hidden="true">→</span>{' '}
                  <strong className={`pl-impact-after ${after < 0 ? 'pl-neg' : ''}`}>{idr(after)}</strong> ({signed(delta)})</span>
              </div>
            )
          })}
          {[...impact.perLiability.entries()].map(([liabId, delta]) => {
            const liab = liabilities.find((a) => a.account_id === liabId)
            if (!liab) return null
            const after = liab.balance_as_of + delta
            return (
              <div className="pl-row" key={liabId}>
                <span className="pl-impact-name"><BrandLogo name={liab.name} size={28} decorative /> {liab.name}</span>
                <span>debt <span className="pl-impact-before">{idr(liab.balance_as_of)}</span>
                  {' '}<span className="pl-impact-arrow" aria-hidden="true">→</span>{' '}
                  <strong className={`pl-impact-after ${after <= 0 ? 'pl-pos' : ''}`}>{after <= 0 ? 'paid off ' : idr(after)}</strong> ({signed(delta)})</span>
              </div>
            )
          })}
          {impact.perLiability.size > 0 && netWorth !== undefined && (() => {
            // Repay: asset down + debt down = net worth unchanged.
            // CC expense: debt up only = net worth down by amount.
            const nwDelta = impact.total
              - [...impact.perLiability.values()].reduce((a, b) => a + b, 0)
            return (
            <div className="pl-row">
              <span> Net worth</span>
              <span>{idr(netWorth)} → <strong>{idr(netWorth + nwDelta)}</strong>
                {' '}({nwDelta === 0 ? 'unchanged' : signed(nwDelta)})</span>
            </div>)
          })()}
          {[...impact.perBudget.entries()].map(([parentId, add]) => {
            const b = budgetParents.find((p) => p.id === parentId)
            if (!b) return null
            const after = b.actual + add
            const over = b.ceiling > 0 && after > b.ceiling
            return (
              <div key={parentId}>
                <div className="pl-row">
                  <span> {b.name}</span>
                  <span><span className="pl-impact-before">{idr(b.actual)}</span>
                    {' '}<span className="pl-impact-arrow" aria-hidden="true">→</span>{' '}
                    <strong className={`pl-impact-after ${over ? 'pl-neg' : ''}`}>{idr(after)}</strong>
                    {b.ceiling > 0 ? ` / ${idr(b.ceiling)}` : ' · no ceiling'}</span>
                </div>
                {b.ceiling > 0 && (
                  <Bar value={after} max={b.ceiling} over={over} label={`${b.name} budget`} />
                )}
                {over && <p className="pl-warn"> {b.name} budget will exceed the ceiling by {idr(after - b.ceiling)}.</p>}
              </div>
            )
          })}
          {[...impact.perAllocation.entries()].map(([name, delta]) => (
            <div className="pl-row" key={name}>
              <span> Allocation · {name}</span>
              <strong>{signed(delta)}</strong>
            </div>
          ))}
          {impactItems.some((it) => it.type === 'EXPENSE' && it.budgetPeriodId !== null && it.budgetPeriodId !== form?.budget_period_id) && (
            <p className="pl-muted"> Other periods are not counted.</p>
          )}
          {balanceAfter < 0 && <p className="pl-warn"> Total balance goes negative — sure?</p>}
        </div>
      )}


      {confirming && (() => {
        const single = confirming === 'single' ? draftItem() : null
        const items = confirming === 'queue' ? queue : (single ? [single] : [])
        if (!items.length) return null
        const defaults: string[] = []
        if (confirming === 'single' && !editing) {
          if (!single?.wifeReimburse && !touched.account) defaults.push('account')
          if ((type === 'EXPENSE' || type === 'INCOME') && !touched.category
              && !initial?.prefill)
            defaults.push('category')
          if ((type === 'TRANSFER' || type === 'LIABILITY_REPAYMENT')
              && !touched.destination && !initial?.prefill)
            defaults.push('destination')
          if (!touched.date && !initial?.date) defaults.push('date (today)')
          if (allocation !== null && !allocationTouched)
            defaults.push('allocation suggestion')
        }
        const parent = single?.parentCategoryId
          ? budgetParents.find((b) => b.id === single.parentCategoryId)
          : undefined
        return (
          <div className="pl-confirm" role="dialog"
            aria-label="Confirm transaction">
            <h3>Confirmation</h3>
            {items.map((it) => (
              <div className="pl-row" key={it.localId}>
                <span>{chip(it.type)} · {it.accountName}
                  {it.toAccountName ? ` → ${it.toAccountName}` : ''}
                  {it.categoryName ? ` · ${it.categoryName}` : ''}
                  {it.allocationName ? ` ·  ${it.allocationName}` : ''}
                  {' '}· {fmtDate(it.date)}
                  {it.description ? ` · ${it.description}` : ''}</span>
                <strong>{idrRaw(it.amount)}</strong>
              </div>
            ))}
            {items.filter((it) => it.recurringObligationId).map((it) => (
              <div className="pl-row" key={`bill-${it.localId}`}>
                <span>Bill due {it.recurringDueDate
                  ? fmtDate(it.recurringDueDate) : ''}
                  {it.recurringNominal
                    ? ` · nominal ${idrRaw(it.recurringNominal)}` : ''}
                  {it.recurringNominal && it.amount < it.recurringNominal
                    ? ` · saved ${idrRaw(it.recurringNominal - it.amount)}`
                    : ''}</span>
                <strong>{it.recurringSettles
                  ? 'Paid in full' : 'Partial — rest stays due'}</strong>
              </div>
            ))}
            {single?.wifeReimburse ? (<>
              <div className="pl-row">
                <span> Becomes wife reimbursement debt</span>
                <strong>{idrRaw(single.amount)}</strong></div>
              <p className="pl-muted pl-hint">
                The expense is recorded once on {fmtDate(single.date)} and reduces the category ceiling. Account balance unchanged; your wife's balance is not tracked.</p>
            </>) : (
            <div className="pl-row"><span>Balance after</span>
              <strong>{idr(balanceAfter)}</strong></div>
            )}
            {parent && single && parent.ceiling > 0 && (
              <div className="pl-row">
                <span> {parent.name} remaining after</span>
                <strong className={parent.ceiling - parent.actual - single.amount < 0 ? 'pl-neg' : ''}>
                  {idr(parent.ceiling - parent.actual - single.amount)}</strong>
              </div>)}
            {defaults.length > 0 && (
              <p className="pl-warn"> Defaults — check: {defaults.join(', ')}.
                These were chosen for you; Cancel to change them.</p>)}
            <Button className="pl-btn-full" disabled={busy}
              onClick={() => confirming === 'queue' ? saveAll() : submitSingle()}>
              {busy ? 'Saving…' : confirming === 'queue'
                ? `Confirm and save all (${queue.length})`
                : 'Confirm and save'}
            </Button>
            <Button variant="secondary" className="pl-btn-full" disabled={busy}
              onClick={() => setConfirming(null)}>
               Cancel — back to form (input kept)
            </Button>
          </div>
        )
      })()}

      {!confirming && (<div className="pl-sticky">
        {queue.length > 0 ? (
          <Button className="pl-btn-full" disabled={busy} onClick={() => setConfirming('queue')}>
            {busy ? 'Saving…' : `Save all (${queue.length})`}
          </Button>
        ) : (
          <Button className="pl-btn-full" disabled={busy} onClick={requestSingle}>
            {busy ? 'Saving…' : editing ? 'Save changes'
              : wifeMode ? 'Record wife reimbursement claim'
              : 'Save transaction'}
          </Button>
        )}
      </div>)}
      {results.map((r, i) => <p className="pl-muted pl-result" key={i}>{r}</p>)}
          <Sheet open={cancelQueueOpen} danger
        title={`Cancel all ${queue.length} queued items?`}
        description="Nothing in the queue has been saved yet. Cancelling discards all queued items."
        confirmLabel="Cancel all" cancelLabel="Keep queue"
        onCancel={() => setCancelQueueOpen(false)}
        onConfirm={() => {
          setCancelQueueOpen(false); setQueue([]); setResults([])
          toast.info('Queue cancelled — nothing was saved.')
        }} />
    </div>
  )
}
