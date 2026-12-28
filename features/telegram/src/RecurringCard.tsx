import { useEffect, useRef, useState } from 'react'
import {
  createRecurringObligation, deleteRecurringObligation, deleteTransaction,
  getFormData, getRecurringCalendar, type CalendarTx,
  type RecurringCalendar, type RecurringOccurrence,
} from './api'
import { useToast } from './toast'
import { compactIdr, idr, idrRaw } from './privacy'

// Display amounts masked via privacy.ts; idrRaw only for
// toasts/native confirm dialogs. compactIdr re-exported for tests.
export { compactIdr }
const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
/** YYYY-MM shifted by n months. */
export const shiftMonth = (ym: string, n: number) => {
  const [y, m] = ym.split('-').map(Number)
  const abs = y * 12 + m - 1 + n
  return `${Math.floor(abs / 12)}-${String(abs % 12 + 1).padStart(2, '0')}`
}
const monthLabel = (ym: string) =>
  new Date(`${ym}-01T00:00:00`).toLocaleDateString('en-GB',
    { month: 'long', year: 'numeric' })

/** Recurring obligations calendar over the budget period (25th-24th),
 *  inspired by the reference UI Alex shared 15 Dec 2026: remaining
 *  total on top, due dates tinted with compact amounts, remaining
 *  schedule listed below. Data is server-computed; empty state
 *  invites adding the first obligation, nothing is invented. */
export default function RecurringCard({ recurring: payload, initData, onDone,
  onAddTransaction, onEditTransaction, onAddOnDate, onPayObligation,
  liabilities = [], openAddSignal = 0, prefillName = null, hideDueStrip = false }: {
  recurring: RecurringCalendar
  initData: string
  onDone: () => void
  onAddTransaction: () => void
  onEditTransaction?: (tx: CalendarTx, date: string) => void
  onAddOnDate?: (date: string) => void
  onPayObligation?: (occ: RecurringOccurrence) => void
  liabilities?: { account_id: number; name: string }[]
  /** Setup checklist tap: open the add-obligation form, prefill
   *  the expected name (amount/day stay Alex's to enter). */
  openAddSignal?: number
  prefillName?: string | null
  /** Home renders the due strip above the fold (G4); hide the
   *  duplicate inside this card. Default keeps it (tests/other). */
  hideDueStrip?: boolean
}) {
  // Alex UAT 15 Dec 2026: calendar month is the default view,
  // payday period (25th-24th) stays one tap away.
  const [view, setView] = useState<'calendar' | 'payday'>('calendar')
  // Collapsible calendar (Alex UAT 15 Dec 2026): header + totals
  // always visible, grid + schedule buka-tutup, default collapsed
  // so Home stays compact; choice persists locally.
  const [expanded, setExpanded] = useState<boolean>(() => {
    try {
      return localStorage.getItem('pl-recurring-expanded') === '1'
    } catch { return false }
  })
  const toggleExpanded = () => setExpanded((v) => {
    try {
      localStorage.setItem('pl-recurring-expanded', v ? '0' : '1')
    } catch { /* private mode */ }
    return !v
  })
  // Selectable months (Alex 15 Dec 2026): calendar view navigates by
  // month (chevrons + chronological picker), payday view by period
  // offset. Non-current windows are fetched read-only from the API;
  // the summary payload covers the current window with no fetch.
  const currentMonth = (payload.views?.calendar ?? payload)
    .period_start.slice(0, 7)
  const [calMonth, setCalMonth] = useState(currentMonth)
  const [paydayOffset, setPaydayOffset] = useState(0)
  const [navData, setNavData] = useState<
    Partial<Record<'calendar' | 'payday', RecurringCalendar>>>({})
  const [navBusy, setNavBusy] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const toastRef = useRef<ReturnType<typeof useToast> | null>(null)
  const isCurrentWindow = view === 'calendar'
    ? calMonth === currentMonth : paydayOffset === 0
  const recurring = isCurrentWindow
    ? (payload.views?.[view] ?? payload)
    : (navData[view] ?? payload.views?.[view] ?? payload)
  const viewLabel = isCurrentWindow
    ? (view === 'calendar' ? 'this month' : 'this period')
    : view === 'calendar' ? `in ${monthLabel(calMonth)}`
    : 'in selected period'
  const monthOptions = Array.from({ length: 25 }, (_, i) =>
    shiftMonth(currentMonth, i - 12))

  useEffect(() => {
    if (isCurrentWindow) return
    let cancelled = false
    setNavBusy(true)
    getRecurringCalendar(initData, view,
      view === 'calendar' ? calMonth : undefined,
      view === 'payday' ? paydayOffset : 0)
      .then((data) => {
        if (!cancelled) setNavData((d) => ({ ...d, [view]: data }))
      })
      .catch((e) => {
        if (!cancelled) toastRef.current?.error(
          `Failed to load ${view === 'calendar'
            ? monthLabel(calMonth) : 'selected period'}: ` +
          `${e instanceof Error ? e.message : 'unknown error'}. ` +
          'Showing the previous window instead.')
      })
      .finally(() => { if (!cancelled) setNavBusy(false) })
    return () => { cancelled = true }
  }, [view, calMonth, paydayOffset, isCurrentWindow, initData,
      refreshKey])
  const toast = useToast()
  toastRef.current = toast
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
  const [selectedDate, setSelectedDate] = useState<string | null>(null)
  const selectedDay = recurring.days.find((d) => d.date === selectedDate)

  // Due safety strip (19 Dec 2026): global across windows, always
  // visible collapsed or expanded, whatever month is selected.
  // Overdue first (red), else nearest unpaid within 60 days.
  const dueSafety = payload.overdue?.[0]
    ?? payload.global_next_due
    ?? recurring.overdue?.[0]
    ?? recurring.global_next_due
    ?? null
  const statusLabel = (o: RecurringOccurrence) =>
    o.payment_status === 'paid' ? '✓ Paid'
    : o.payment_status === 'partial'
      ? `Partial · ${idr(o.remaining_amount)} left`
      : o.overdue ? `Overdue ${o.days_late}d` : 'Unpaid'

  const firstWeekday = recurring.days.length
    ? new Date(`${recurring.days[0].date}T00:00:00`).getDay() : 0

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
          `due every day ${day} saved. It now shows on the calendar.`)
      setName(''); setAmount(''); setDueDay('')
      setStartDate(''); setEndDate(''); setCategoryId(''); setAccountId('')
      setShowForm(false)
      setRefreshKey((k) => k + 1)
      onDone()
    } catch (e) {
      toast.error(`Failed to save recurring obligation ${name.trim()}: ` +
        `${e instanceof Error ? e.message : 'unknown error'}. ` +
        'Nothing was saved; your input is kept — fix it and tap Save again.')
    } finally { setBusy('') }
  }

  async function remove(id: number, label: string, amt: number) {
    if (busy || !confirm(
      `Delete recurring obligation "${label}" (${idrRaw(amt)} per month)?`)) return
    setBusy(`del-${id}`)
    try {
      await deleteRecurringObligation(initData, id)
      toast.success(`Recurring obligation ${label} deleted.`)
      setRefreshKey((k) => k + 1)
      onDone()
    } catch (e) {
      toast.error(`Failed to delete recurring obligation ${label}: ` +
        `${e instanceof Error ? e.message : 'unknown error'}`)
    } finally { setBusy('') }
  }

  async function removeTx(tx: CalendarTx) {
    if (busy || !confirm(
      `Delete transaction "${tx.description}" (${idrRaw(Math.abs(tx.amount))})?\n\n` +
      'Balances and allocation actuals will revert.')) return
    setBusy(`deltx-${tx.id}`)
    try {
      await deleteTransaction(initData, tx.id)
      toast.success(`Transaction ${tx.description} ${idrRaw(Math.abs(tx.amount))} deleted. Balances reverted.`)
      setRefreshKey((k) => k + 1)
      onDone()
    } catch (e) {
      toast.error(`Failed to delete transaction ${tx.description}: ` +
        `${e instanceof Error ? e.message : 'unknown error'}. Nothing was deleted.`)
    } finally { setBusy('') }
  }

  return (
    <div className="tma-card tma-recurring" ref={cardRef}>
      <div className="tma-recurring-head">
        <span className="tma-recurring-icon" aria-hidden="true">🔁</span>
        <div className="tma-recurring-title">
          <h2>Recurring</h2>
          <p className="tma-muted tma-hint">
            {view === 'calendar'
              ? new Date(`${recurring.period_start}T00:00:00`)
                  .toLocaleDateString('en-GB',
                    { month: 'long', year: 'numeric' })
              : `Period ${fmtDay(recurring.period_start)} → ${fmtDay(recurring.period_end)}`}
          </p>
        </div>
        <button type="button" className="tma-recurring-add"
          onClick={onAddTransaction}>
          ＋ Add
        </button>
      </div>

      <div className="tma-recurring-toggle" role="group"
        aria-label="Recurring calendar view">
        <button type="button" aria-pressed={view === 'calendar'}
          className={view === 'calendar' ? 'active' : ''}
          onClick={() => { setView('calendar'); setSelectedDate(null) }}>Calendar</button>
        <button type="button" aria-pressed={view === 'payday'}
          className={view === 'payday' ? 'active' : ''}
          onClick={() => { setView('payday'); setSelectedDate(null) }}>Payday</button>
      </div>

      <div className="tma-recurring-nav">
        <button type="button" aria-label={view === 'calendar'
            ? 'Previous month' : 'Previous period'}
          disabled={navBusy}
          onClick={() => {
            setSelectedDate(null)
            if (view === 'calendar') {
              setCalMonth((m) => shiftMonth(m, -1))
            } else setPaydayOffset((o) => Math.max(-24, o - 1))
          }}>‹</button>
        {view === 'calendar' ? (
          <select aria-label="Select calendar month" value={calMonth}
            disabled={navBusy}
            onChange={(e) => {
              setSelectedDate(null); setCalMonth(e.target.value)
            }}>
            {monthOptions.map((ym) => (
              <option key={ym} value={ym}>{monthLabel(ym)}</option>
            ))}
          </select>
        ) : (
          <span className="tma-recurring-nav-label">
            {paydayOffset === 0 ? 'Current period'
              : paydayOffset > 0 ? `+${paydayOffset} period(s) ahead`
              : `${paydayOffset} period(s) back`}
          </span>
        )}
        <button type="button" aria-label={view === 'calendar'
            ? 'Next month' : 'Next period'}
          disabled={navBusy}
          onClick={() => {
            setSelectedDate(null)
            if (view === 'calendar') {
              setCalMonth((m) => shiftMonth(m, 1))
            } else setPaydayOffset((o) => Math.min(24, o + 1))
          }}>›</button>
        {!isCurrentWindow && (
          <button type="button" className="tma-recurring-nav-reset"
            disabled={navBusy}
            onClick={() => {
              setSelectedDate(null)
              setCalMonth(currentMonth); setPaydayOffset(0)
            }}>Today</button>
        )}
        {navBusy && <span className="tma-muted tma-hint">Loading…</span>}
      </div>

      <div className="tma-recurring-totals">
        <div>
          <strong className="tma-neg">
            {recurring.total_remaining > 0
              ? idr(-recurring.total_remaining) : idr(0)}
          </strong>
          <span className="tma-muted">still due {viewLabel}</span>
        </div>
        <div className="tma-recurring-total-right">
          <strong>{idr(recurring.total_period)}</strong>
          <span className="tma-muted">total {viewLabel}</span>
        </div>
      </div>

      {dueSafety && !hideDueStrip && (
        <button type="button"
          className={'tma-recurring-nextdue'
            + (dueSafety.overdue ? ' overdue' : '')}
          aria-label={`Pay ${dueSafety.name} ${idr(dueSafety.remaining_amount)} due ${fmtDay(dueSafety.date)}`}
          onClick={() => onPayObligation?.(dueSafety)}>
          {dueSafety.overdue ? '🚨 Overdue' : '⏰ Next due'}{' '}
          <strong>{fmtDay(dueSafety.date)}</strong>
          {' · '}{dueSafety.name}{' · '}
          <strong className="tma-neg">
            {idr(dueSafety.remaining_amount)}</strong>
          {dueSafety.overdue
            ? ` · ${dueSafety.days_late}d late` : ''}
          {dueSafety.payment_status === 'partial' ? ' · partial' : ''}
          {' · Pay ›'}
        </button>
      )}

      <button type="button" className="tma-recurring-expand"
        aria-expanded={expanded} onClick={toggleExpanded}>
        {expanded ? 'Hide ▴' : 'Calendar ▾'}
      </button>

      {expanded && (<>
      <div className="tma-cal" role="grid"
        aria-label={`Obligations calendar ${recurring.period_start} to ${recurring.period_end}`}>
        {WEEKDAYS.map((w) => (
          <span key={w} className="tma-cal-weekday" aria-hidden="true">{w}</span>
        ))}
        {Array.from({ length: firstWeekday }, (_, i) => (
          <span key={`blank-${i}`} className="tma-cal-blank" aria-hidden="true" />
        ))}
        {recurring.days.map((d) => (
          <button type="button" key={d.date} role="gridcell"
            aria-pressed={selectedDate === d.date}
            onClick={() => setSelectedDate(
              selectedDate === d.date ? null : d.date)}
            className={'tma-cal-day'
              + (d.total > 0 ? ' due' : '')
              + (d.is_today ? ' today' : '')
              + (d.is_past ? ' past' : '')
              + (selectedDate === d.date ? ' selected' : '')}
            title={d.items.length
              ? d.items.map((i) => `${i.name} ${idr(i.amount)}`).join(', ')
              : undefined}
            aria-label={d.items.length
              ? `${fmtDay(d.date)}: ${d.items.map((i) => `${i.name} ${idr(i.amount)}`).join(', ')}`
              : fmtDay(d.date)}>
            <span className="tma-cal-num">{d.day}</span>
            {d.total > 0 && (
              <span className="tma-cal-amt">{compactIdr(d.total)}</span>
            )}
            {(d.transactions?.length ?? 0) > 0 && (
              <span className="tma-cal-dot" aria-hidden="true" />
            )}
          </button>
        ))}
      </div>

      {selectedDay && (
        <div className="tma-cal-panel">
          <div className="tma-recurring-subhead">
            <span>📅 {fmtDay(selectedDay.date)}</span>
            <button type="button" className="tma-cal-close"
              aria-label="Close date detail"
              onClick={() => setSelectedDate(null)}>✖️</button>
          </div>
          {(selectedDay.transactions?.length ?? 0) === 0
            && selectedDay.items.length === 0 && (
            <p className="tma-muted tma-hint">
              📭 Nothing due.
            </p>
          )}
          {(selectedDay.transactions ?? []).map((tx) => (
            <div className="tma-grid-row" key={`tx-${tx.id}`}>
              <button type="button" className="tma-name tma-tx-open"
                aria-label={`Edit transaction ${tx.description}`}
                onClick={() => onEditTransaction?.(tx, selectedDay.date)}>
                {tx.tx_type === 'INCOME' ? '🟢'
                  : tx.tx_type === 'EXPENSE' ? '🔴' : '🔁'}{' '}
                {tx.description}
                <small className="tma-muted"> · actual
                  {tx.category_name ? ` · ${tx.category_name}` : ''}
                                  </small></button>
              <span className="tma-actions">
                <strong className={`tma-amt ${tx.amount < 0
                  ? 'tma-neg' : 'tma-pos'}`}>{idr(tx.amount)}</strong>
                <button type="button" className="tma-del"
                  aria-label={`Delete transaction ${tx.description}`}
                  disabled={busy === `deltx-${tx.id}`}
                  onClick={() => removeTx(tx)}>🗑️</button>
              </span>
            </div>
          ))}
          {onAddOnDate && (
            <button type="button" className="tma-recurring-add-obligation"
              onClick={() => onAddOnDate(selectedDay.date)}>
              ＋ Add on {fmtDay(selectedDay.date)}
            </button>
          )}
          {selectedDay.items.map((item) => (
            <div className="tma-grid-row"
              key={`due-${item.obligation_id}-${item.date}`}>
              <span className="tma-name">🔁 {item.name}
                <small className="tma-muted"> · {statusLabel(item)}
                </small></span>
              <span className="tma-actions">
                <strong className={`tma-amt ${item.payment_status === 'paid' ? 'tma-pos' : 'tma-neg'}`}>
                  {item.payment_status === 'paid'
                    ? idr(item.amount)
                    : idr(-item.remaining_amount)}</strong>
                {item.remaining_amount > 0 && onPayObligation && (
                  <button type="button" className="tma-pay-btn"
                    aria-label={`Pay ${item.name}`}
                    onClick={() => onPayObligation(item)}>Pay</button>
                )}
              </span>
            </div>
          ))}
        </div>
      )}

      {recurring.items.length === 0 ? (
        <p className="tma-muted tma-hint">📭 No recurring yet.</p>
      ) : (<>
        <div className="tma-recurring-subhead">
          <span>{isCurrentWindow ? 'Remaining' : 'Scheduled'} {viewLabel}</span>
          <span className="tma-muted">
            {recurring.remaining_count} schedule{recurring.remaining_count === 1 ? '' : 's'}
          </span>
        </div>
        {recurring.remaining_items.length === 0 && (
          <p className="tma-muted tma-hint">
            ✅ None left due {viewLabel}.
          </p>
        )}
        {recurring.remaining_items.map((item) => (
          <div className="tma-grid-row" key={item.id}>
            <span className="tma-name">🔁 {item.name}
              <small className="tma-muted">
                {' '}· {item.occurrences.map((o) =>
                  `${fmtDay(o.date)} ${statusLabel(o)}`).join(', ')}
                {' '}· {item.start_date && item.start_date === item.end_date
                  ? 'one-time' : 'monthly'}
                {item.account_name ? ` · ${item.account_name}`
                  : item.category_name ? ` · ${item.category_name}` : ''}
              </small></span>
            <span className="tma-actions">
              <strong className="tma-amt tma-neg">
                {idr(item.occurrences[0]?.remaining_amount ?? item.amount)}
              </strong>
              {item.occurrences[0] && onPayObligation && (
                <button type="button" className="tma-pay-btn"
                  aria-label={`Pay ${item.name}`}
                  onClick={() => onPayObligation(item.occurrences[0])}>
                  Pay</button>
              )}
              <button type="button" className="tma-del"
                aria-label={`Delete recurring ${item.name}`}
                disabled={busy === `del-${item.id}`}
                onClick={() => remove(item.id, item.name, item.amount)}>
                🗑️</button>
            </span>
          </div>
        ))}
        {recurring.items.flatMap((item) => item.occurrences
          .filter((o) => o.payment_status === 'paid')
          .map((o) => (
            <div className="tma-grid-row"
              key={`paid-${o.obligation_id}-${o.date}`}>
              <span className="tma-name">🔁 {o.name}
                <small className="tma-muted">
                  {' '}· {fmtDay(o.date)} · ✓ Paid</small></span>
              <strong className="tma-amt tma-pos">{idr(o.amount)}</strong>
            </div>
          )))}
      </>)}

      </>)}

      <button type="button" className="tma-recurring-add-obligation"
        aria-expanded={showForm} onClick={openForm}>
        {showForm ? '✖️ Close obligation form'
          : '🔁 Add recurring obligation'}
      </button>

      {showForm && (
        <div className="tma-form tma-recurring-form">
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
          <p className="tma-muted tma-hint">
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
          <button type="button" className="tma-submit"
            disabled={busy === 'save'} onClick={save}>
            {busy === 'save' ? 'Saving…' : '💾 Save recurring obligation'}
          </button>
        </div>
      )}
    </div>
  )
}
