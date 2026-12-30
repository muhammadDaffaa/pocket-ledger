import { useEffect, useRef, useState } from 'react'
import {
  createRecurringObligation, deleteRecurringObligation,
  getFormData, type RecurringCalendar, type RecurringOccurrence,
} from './api'
import { useToast } from './toast'
import { compactIdr, idr, idrRaw } from './privacy'
import { BrandLogo, Card, Sheet } from './components'

// Display amounts masked via privacy.ts; idrRaw only for toasts.
export { compactIdr }
const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Upcoming obligations list (calendar grid revoked by Alex
 *  28 Dec 2026): next-due strip stays on Home above the fold;
 *  this card lists overdue + remaining occurrences compactly,
 *  paid ones muted, CRUD form intact. Data is server-computed. */
export default function RecurringCard({ recurring: payload, initData, onDone,
  onAddTransaction, onPayObligation,
  liabilities = [], openAddSignal = 0, prefillName = null, hideDueStrip = false }: {
  recurring: RecurringCalendar
  initData: string
  onDone: () => void
  onAddTransaction: () => void
  onPayObligation?: (occ: RecurringOccurrence) => void
  liabilities?: { account_id: number; name: string }[]
  openAddSignal?: number
  prefillName?: string | null
  hideDueStrip?: boolean
}) {
  const recurring = payload
  const [open, setOpen] = useState(() => { try { return localStorage.getItem('pl-upcoming-open') !== '0' } catch { return true } })
  const dueSafety = payload.overdue?.[0] ?? payload.global_next_due ?? null
  const seen = new Set<string>()
  const upcoming = [
    ...(payload.overdue ?? []),
    ...recurring.remaining_items.flatMap((i) => i.occurrences),
    ...(payload.global_next_due ? [payload.global_next_due] : []),
  ].filter((o) => {
    const k = `${o.obligation_id}-${o.date}`
    if (seen.has(k) || o.remaining_amount <= 0) return false
    seen.add(k); return true
  }).sort((a, b) => a.date.localeCompare(b.date))
  const paid = recurring.items.flatMap((i) => i.occurrences
    .filter((o) => o.payment_status === 'paid'))
  const itemById = new Map(recurring.items.map((i) => [i.id, i]))
  const toast = useToast()
  const [showForm, setShowForm] = useState(false)
  const [name, setName] = useState('')
  const [amount, setAmount] = useState('')
  const [dueDay, setDueDay] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [categories, setCategories] = useState<
    { id: number; name: string }[]>([])
  const [busy, setBusy] = useState('')
  // G7: destructive confirmations via Sheet (was native confirm()).
  const [pending, setPending] = useState<{
    title: string; description?: string; run: () => Promise<void>
  } | null>(null)

  const statusLabel = (o: RecurringOccurrence) =>
    o.payment_status === 'paid' ? '✓ Paid'
    : o.payment_status === 'partial'
      ? `Partial · ${idr(o.remaining_amount)} left`
      : o.overdue ? `Overdue ${o.days_late}d` : 'Unpaid'

  async function openForm() {
    setShowForm((v) => !v)
    if (categories.length === 0) {
      try {
        const fd = await getFormData(initData)
        setCategories(fd.categories
          .filter((c) => (c.tx_type === 'EXPENSE' || c.tx_type === 'ALLOCATION') && c.active !== false)
          .map((c) => ({ id: c.id, name: c.name })))
      } catch { /* category stays optional */ }
    }
  }

  const cardRef = useRef<HTMLDivElement>(null)
  const seenSignal = useRef(0)
  useEffect(() => {
    if (!openAddSignal || openAddSignal === seenSignal.current) return
    seenSignal.current = openAddSignal
    if (prefillName) setName((cur) => cur || prefillName)
    if (!showForm) void openForm()
    const reduce = typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    cardRef.current?.scrollIntoView?.({
      behavior: reduce ? 'auto' : 'smooth', block: 'start' })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openAddSignal])

  async function save() {
    if (busy) return
    const amt = Number(amount.replace(/\D/g, '')) || 0
    const day = Number(dueDay) || 0
    if (!name.trim() || amt <= 0 || day < 1 || day > 31
        || (startDate && endDate && startDate > endDate)) {
      toast.error('Failed to save recurring obligation: name is required, ' +
        'amount must be above 0, due day must be 1-31, and start date ' +
        'must be on or before end date. ' +
        'Nothing was saved; fix the fields and tap Save again.')
      return
    }
    setBusy('save')
    try {
      await createRecurringObligation(initData, {
        name: name.trim(), amount: amt, due_day: day,
        category_id: categoryId ? Number(categoryId) : null,
        account_id: accountId ? Number(accountId) : null,
        start_date: startDate || null, end_date: endDate || null,
      })
      toast.success(startDate && startDate === endDate
        ? `One-time obligation ${name.trim()} ${idrRaw(amt)} ` +
          `due ${fmtDay(startDate)} saved. It only shows on that date.`
        : `Recurring obligation ${name.trim()} ${idrRaw(amt)} ` +
          `due every day ${day} saved. It now shows in Upcoming obligations.`)
      setName(''); setAmount(''); setDueDay('')
      setStartDate(''); setEndDate(''); setCategoryId(''); setAccountId('')
      setShowForm(false)
      onDone()
    } catch (e) {
      toast.error(`Failed to save recurring obligation ${name.trim()}: ` +
        `${e instanceof Error ? e.message : 'unknown error'}. ` +
        'Nothing was saved; your input is kept — fix it and tap Save again.')
    } finally { setBusy('') }
  }

  function remove(id: number, label: string, amt: number) {
    if (busy) return
    setPending({
      title: `Delete recurring obligation "${label}" (${idrRaw(amt)} per month)?`,
      run: () => doRemove(id, label),
    })
  }
  async function doRemove(id: number, label: string) {
    if (busy) return
    setBusy(`del-${id}`)
    try {
      await deleteRecurringObligation(initData, id)
      toast.success(`Recurring obligation ${label} deleted.`)
      onDone()
    } catch (e) {
      toast.error(`Failed to delete recurring obligation ${label}: ` +
        `${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }

  return (
    <div ref={cardRef} className="pl-recurring-wrap"><Card className="pl-recurring">
      <div className="pl-recurring-head">
        <span className="pl-recurring-icon" aria-hidden="true"></span>
        <div className="pl-recurring-title">
          <button type="button" className="pl-collapse-head" aria-expanded={open}
            onClick={() => { const n = !open; setOpen(n); try { localStorage.setItem('pl-upcoming-open', n ? '1' : '0') } catch { /* private mode */ } }}>
            <span className="pl-card-title">Upcoming obligations</span>
            <span className="pl-collapse-action">{open ? 'Close ▾' : 'Open ▸'}</span>
          </button>
          <p className="pl-muted pl-hint">
            Period {fmtDay(recurring.period_start)} → {fmtDay(recurring.period_end)}
          </p>
        </div>
        <button type="button" className="pl-recurring-add"
          onClick={onAddTransaction}>＋ Add</button>
      </div>
      {open && (<><div className="pl-recurring-totals">
        <div>
          <strong className="pl-neg">
            {recurring.total_remaining > 0 ? idr(-recurring.total_remaining) : idr(0)}
          </strong>
          <span className="pl-muted">still due this period</span>
        </div>
        <div className="pl-recurring-total-right">
          <strong>{idr(recurring.total_period)}</strong>
          <span className="pl-muted">total this period</span>
        </div>
      </div>
      {dueSafety && !hideDueStrip && (
        <button type="button"
          className={'pl-recurring-nextdue' + (dueSafety.overdue ? ' overdue' : '')}
          aria-label={`Pay ${dueSafety.name} ${idr(dueSafety.remaining_amount)} due ${fmtDay(dueSafety.date)}`}
          onClick={() => onPayObligation?.(dueSafety)}>
          <BrandLogo name={dueSafety.name} size={28} decorative />
          {dueSafety.overdue ? 'Overdue' : 'Next due'}{' '}
          <strong>{fmtDay(dueSafety.date)}</strong>
          {' · '}{dueSafety.name}{' · '}
          <strong className="pl-neg">{idr(dueSafety.remaining_amount)}</strong>
          {dueSafety.overdue ? ` · ${dueSafety.days_late}d late` : ''}
          {dueSafety.payment_status === 'partial' ? ' · partial' : ''}
          {' · Pay ›'}
        </button>
      )}
      {recurring.items.length === 0 && upcoming.length === 0 ? (
        <p className="pl-muted pl-hint">No recurring yet.</p>
      ) : (<>
        {upcoming.length === 0 && (
          <p className="pl-muted pl-hint">None left due this period.</p>
        )}
        {upcoming.map((o) => {
          const item = itemById.get(o.obligation_id)
          return (
          <div className="pl-grid-row" key={`${o.obligation_id}-${o.date}`}>
            <span className="pl-name">
              <BrandLogo name={o.name} size={24} decorative /> {o.name}
              <small className="pl-muted"> · {fmtDay(o.date)} · {statusLabel(o)}
                {item?.start_date && item.start_date === item.end_date
                  ? ' · one-time' : ' · monthly'}
                {item?.account_name ? ` · ${item.account_name}`
                  : item?.category_name ? ` · ${item.category_name}` : ''}
              </small></span>
            <span className="pl-row-actions">
              <strong className="pl-amt pl-neg">{idr(-o.remaining_amount)}</strong>
              {onPayObligation && (
                <button type="button" className="pl-pay-btn"
                  aria-label={`Pay ${o.name}`}
                  onClick={() => onPayObligation(o)}>Pay</button>
              )}
              {item && (
                <button type="button" className="pl-icon-btn"
                  aria-label={`Delete recurring ${o.name}`}
                  disabled={busy === `del-${item.id}`}
                  onClick={() => remove(item.id, item.name, item.amount)}>🗑️</button>
              )}
            </span>
          </div>)})}
        {paid.map((o) => (
          <div className="pl-grid-row" key={`paid-${o.obligation_id}-${o.date}`}>
            <span className="pl-name"> {o.name}
              <small className="pl-muted"> · {fmtDay(o.date)} · ✓ Paid</small></span>
            <strong className="pl-amt pl-pos">{idr(o.amount)}</strong>
          </div>
        ))}
      </>)}
      <button type="button" className="pl-recurring-add-obligation"
        aria-expanded={showForm} onClick={openForm}>
        {showForm ? '✖️ Close obligation form'
          : ' Add recurring obligation'}
      </button>

      {showForm && (
        <div className="pl-form pl-recurring-form">
          <label>Name
            <input value={name} onChange={(e) => setName(e.target.value)}
              placeholder="PLN / Internet / Pulsa" maxLength={100} /></label>
          <label>Monthly amount (Rp)
            <input inputMode="numeric" value={amount}
              onChange={(e) => setAmount(e.target.value.replace(/\D/g, ''))}
              placeholder="500000" /></label>
          <label>Due day (1-31)
            <input inputMode="numeric" value={dueDay}
              onChange={(e) => setDueDay(
                e.target.value.replace(/\D/g, '').slice(0, 2))}
              placeholder="20" /></label>
          <label>Only from (optional)
            <input type="date" value={startDate}
              onChange={(e) => setStartDate(e.target.value)} /></label>
          <label>Only until (optional)
            <input type="date" value={endDate}
              onChange={(e) => setEndDate(e.target.value)} /></label>
          <p className="pl-muted pl-hint">
            Same from/until date = one-time mark, no monthly repeat.
          </p>
          <label>Category (optional)
            <select value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">— none —</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select></label>
          <label>Pay to liability (optional)
            <select value={accountId}
              onChange={(e) => setAccountId(e.target.value)}>
              <option value="">— expense / none —</option>
              {liabilities.map((a) => (
                <option key={a.account_id} value={a.account_id}>
                  {a.name}</option>
              ))}
            </select></label>
          <button type="button" className="pl-btn pl-btn-primary pl-btn-full"
            disabled={busy === 'save'} onClick={save}>
            {busy === 'save' ? 'Saving…' : 'Save recurring obligation'}
          </button>
        </div>
      )}
      </>)}
      <Sheet open={pending !== null} danger
        title={pending?.title ?? ''}
        description={pending?.description}
        confirmLabel="Delete" cancelLabel="Keep"
        onCancel={() => setPending(null)}
        onConfirm={() => {
          const action = pending
          setPending(null)
          if (action) void action.run()
        }} />
    </Card></div>
  )
}
