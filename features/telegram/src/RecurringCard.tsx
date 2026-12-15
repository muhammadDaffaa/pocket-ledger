import { useState } from 'react'
import {
  createRecurringObligation, deleteRecurringObligation, getFormData,
  type RecurringCalendar,
} from './api'
import { useToast } from './toast'

const idr = (n: number) =>
  (n < 0 ? '-Rp' : 'Rp') + Math.abs(n).toLocaleString('id-ID')
/** Compact cell amount: 16000 -> 16rb, 1250000 -> 1,3jt. */
export const compactIdr = (n: number) => {
  if (n >= 1_000_000) return `${(n / 1_000_000).toLocaleString('id-ID', { maximumFractionDigits: 1 })}jt`
  if (n >= 1_000) return `${Math.round(n / 1_000)}rb`
  return String(n)
}
const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

/** Recurring obligations calendar over the budget period (25th-24th),
 *  inspired by the reference UI Alex shared 15 Dec 2026: remaining
 *  total on top, due dates tinted with compact amounts, remaining
 *  schedule listed below. Data is server-computed; empty state
 *  invites adding the first obligation, nothing is invented. */
export default function RecurringCard({ recurring, initData, onDone }: {
  recurring: RecurringCalendar
  initData: string
  onDone: () => void
}) {
  const toast = useToast()
  const [showForm, setShowForm] = useState(false)
  const [name, setName] = useState('')
  const [amount, setAmount] = useState('')
  const [dueDay, setDueDay] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [categories, setCategories] = useState<
    { id: number; name: string }[]>([])
  const [busy, setBusy] = useState('')

  const firstWeekday = recurring.days.length
    ? new Date(`${recurring.days[0].date}T00:00:00`).getDay() : 0

  async function openForm() {
    setShowForm((v) => !v)
    if (categories.length === 0) {
      try {
        const fd = await getFormData(initData)
        setCategories(fd.categories
          .filter((c) => c.tx_type === 'EXPENSE' && c.active !== false)
          .map((c) => ({ id: c.id, name: c.name })))
      } catch { /* category stays optional */ }
    }
  }

  async function save() {
    if (busy) return
    const amt = Number(amount.replace(/\D/g, '')) || 0
    const day = Number(dueDay) || 0
    if (!name.trim() || amt <= 0 || day < 1 || day > 31) {
      toast.error('Failed to save recurring obligation: name is required, ' +
        'amount must be above 0, and due day must be 1-31. ' +
        'Nothing was saved; fix the fields and tap Save again.')
      return
    }
    setBusy('save')
    try {
      await createRecurringObligation(initData, {
        name: name.trim(), amount: amt, due_day: day,
        category_id: categoryId ? Number(categoryId) : null,
      })
      toast.success(`Recurring obligation ${name.trim()} ${idr(amt)} ` +
        `due every day ${day} saved. It now shows on the period calendar.`)
      setName(''); setAmount(''); setDueDay(''); setCategoryId('')
      setShowForm(false)
      onDone()
    } catch (e) {
      toast.error(`Failed to save recurring obligation ${name.trim()}: ` +
        `${e instanceof Error ? e.message : 'unknown error'}. ` +
        'Nothing was saved; your input is kept — fix it and tap Save again.')
    } finally { setBusy('') }
  }

  async function remove(id: number, label: string, amt: number) {
    if (busy || !confirm(
      `Delete recurring obligation "${label}" (${idr(amt)} per month)?`)) return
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
    <div className="tma-card tma-recurring">
      <div className="tma-recurring-head">
        <span className="tma-recurring-icon" aria-hidden="true">🔁</span>
        <div className="tma-recurring-title">
          <h2>Recurring obligations</h2>
          <p className="tma-muted tma-hint">
            Period {fmtDay(recurring.period_start)} → {fmtDay(recurring.period_end)}
          </p>
        </div>
        <button type="button" className="tma-recurring-add"
          aria-expanded={showForm} onClick={openForm}>
          {showForm ? 'Close' : '＋ Add'}
        </button>
      </div>

      <div className="tma-recurring-totals">
        <div>
          <strong className="tma-neg">
            {recurring.total_remaining > 0
              ? `-${idr(recurring.total_remaining)}` : idr(0)}
          </strong>
          <span className="tma-muted">still due this period</span>
        </div>
        <div className="tma-recurring-total-right">
          <strong>{idr(recurring.total_period)}</strong>
          <span className="tma-muted">total this period</span>
        </div>
      </div>

      <div className="tma-cal" role="grid"
        aria-label={`Obligations calendar ${recurring.period_start} to ${recurring.period_end}`}>
        {WEEKDAYS.map((w) => (
          <span key={w} className="tma-cal-weekday" aria-hidden="true">{w}</span>
        ))}
        {Array.from({ length: firstWeekday }, (_, i) => (
          <span key={`blank-${i}`} className="tma-cal-blank" aria-hidden="true" />
        ))}
        {recurring.days.map((d) => (
          <span key={d.date} role="gridcell"
            className={'tma-cal-day'
              + (d.total > 0 ? ' due' : '')
              + (d.is_today ? ' today' : '')
              + (d.is_past ? ' past' : '')}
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
          </span>
        ))}
      </div>

      {recurring.items.length === 0 ? (
        <p className="tma-muted tma-hint">
          📭 No recurring obligations yet. Tap ＋ Add to record bills and
          subscriptions (PLN, internet, pulsa, installments) with their
          due day — the calendar then shows what is still due each period.
        </p>
      ) : (<>
        <div className="tma-recurring-subhead">
          <span>Remaining this period</span>
          <span className="tma-muted">
            {recurring.remaining_count} schedule{recurring.remaining_count === 1 ? '' : 's'}
          </span>
        </div>
        {recurring.remaining_items.length === 0 && (
          <p className="tma-muted tma-hint">
            ✅ Nothing left due this period.
          </p>
        )}
        {recurring.remaining_items.map((item) => (
          <div className="tma-grid-row" key={item.id}>
            <span className="tma-name">🔁 {item.name}
              <small className="tma-muted">
                {' '}· {item.occurrences.map((o) => fmtDay(o.date)).join(', ')}
                {' '}· monthly
                {item.category_name ? ` · ${item.category_name}` : ''}
              </small></span>
            <span className="tma-actions">
              <strong className="tma-amt tma-neg">{idr(item.amount)}</strong>
              <button type="button" className="tma-del"
                aria-label={`Delete recurring ${item.name}`}
                disabled={busy === `del-${item.id}`}
                onClick={() => remove(item.id, item.name, item.amount)}>
                🗑️</button>
            </span>
          </div>
        ))}
      </>)}

      {showForm && (
        <div className="tma-form tma-recurring-form">
          <label>Name
            <input value={name} onChange={(e) => setName(e.target.value)}
              placeholder="PLN / Internet / Pulsa" maxLength={100} /></label>
          <label>Amount per month (Rp)
            <input inputMode="numeric" value={amount}
              onChange={(e) => setAmount(e.target.value.replace(/\D/g, ''))}
              placeholder="500000" /></label>
          <label>Due day of month (1-31)
            <input inputMode="numeric" value={dueDay}
              onChange={(e) => setDueDay(
                e.target.value.replace(/\D/g, '').slice(0, 2))}
              placeholder="20" /></label>
          <label>Category (optional)
            <select value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">— none —</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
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
