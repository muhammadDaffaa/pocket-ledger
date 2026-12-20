import { useEffect, useRef, useState } from 'react'
import {
  getTransactionHistory, type RecentTransaction,
} from './api'
import { idr } from './privacy'
import { fundingLabel, isReimbursementFunding } from './reimbursement'

export const RECENT_PAGE_SIZE = 5

const fmtDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', {
        day: 'numeric', month: 'short', year: 'numeric' })
}

const txAmount = (tx: RecentTransaction) => {
  if (tx.tx_type === 'TRANSFER') {
    return Math.max(0, ...tx.movements.map((m) => Math.abs(m.balance_delta)))
  }
  const moved = tx.movements.reduce((a, m) => a + m.balance_delta, 0)
  if (moved !== 0) return moved
  // Wife-fronted claim expense: no account movement at purchase;
  // the item amount is the expense (shown negative).
  const itemTotal = (tx.items ?? []).reduce((a, i) => a + i.amount, 0)
  return tx.tx_type === 'EXPENSE' && itemTotal > 0 ? -itemTotal : moved
}

/** Recent history (Alex 19 Dec 2026): hide/open collapsible so the
 *  Add form is not pushed into a long scroll, max 5 historical rows
 *  per page with Prev/Next paging over the full history (server
 *  paged). Default collapsed from Add, open from Transactions tab. */
export default function RecentHistory({ initData, initialItems,
  initialTotal, startOpen, openSignal, onEdit, onDelete, onRefresh }: {
  initData: string
  initialItems: RecentTransaction[]
  initialTotal: number
  startOpen: boolean
  openSignal: number
  onEdit: (tx: RecentTransaction, amount: number) => void
  onDelete: (tx: RecentTransaction, amount: number) => Promise<boolean>
  onRefresh: () => void
}) {
  const [open, setOpen] = useState(startOpen)
  const [page, setPage] = useState(1)
  const [items, setItems] = useState<RecentTransaction[]>(
    () => initialItems.slice(0, RECENT_PAGE_SIZE))
  const [total, setTotal] = useState(initialTotal)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const pages = Math.max(1, Math.ceil(total / RECENT_PAGE_SIZE))
  const latest = initialItems[0]

  // Summary refresh (add/edit elsewhere): reset to page 1 with the
  // fresh first page — unless this component just deleted a row and
  // already clamped/refetched its page (suppress one reset).
  const suppressReset = useRef(false)
  const signature = `${initialTotal}:${initialItems.map((t) => t.id).join(',')}`
  const seenSignature = useRef(signature)
  useEffect(() => {
    if (seenSignature.current === signature) return
    seenSignature.current = signature
    if (suppressReset.current) {
      suppressReset.current = false
      setTotal(initialTotal)
      return
    }
    setPage(1)
    setItems(initialItems.slice(0, RECENT_PAGE_SIZE))
    setTotal(initialTotal)
    setError('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature])

  // Navigation intent: center Add collapses, Transactions tab opens.
  const seenSignal = useRef(openSignal)
  useEffect(() => {
    if (seenSignal.current === openSignal) return
    seenSignal.current = openSignal
    setOpen(startOpen)
  }, [openSignal, startOpen])

  async function fetchPage(target: number) {
    setLoading(true)
    setError('')
    try {
      let result = await getTransactionHistory(
        initData, target, RECENT_PAGE_SIZE)
      // Clamp: deleting the last row of the last page (or a refresh
      // shrinking history) must not leave an empty page behind.
      if (result.total > 0 && result.items.length === 0
          && result.page > 1) {
        result = await getTransactionHistory(
          initData, result.pages, RECENT_PAGE_SIZE)
      }
      setItems(result.items)
      setTotal(result.total)
      setPage(Math.min(result.page, result.pages))
      return true
    } catch (e) {
      setError(e instanceof Error && e.message
        ? e.message : 'Failed to load history.')
      return false
    } finally {
      setLoading(false)
    }
  }

  async function remove(tx: RecentTransaction, amount: number) {
    const done = await onDelete(tx, amount)
    if (!done) return
    suppressReset.current = true
    await fetchPage(page)
    onRefresh()
  }

  if (total === 0 && items.length === 0) {
    return <p className="tma-muted tma-hint">📭 No transactions yet.</p>
  }

  return (
    <div className="tma-recent-list">
      <button type="button" className="tma-recent-head"
        aria-expanded={open} aria-controls="tma-recent-body"
        aria-label={open ? 'Hide recent transactions'
          : 'Show recent transactions'}
        onClick={() => setOpen((v) => !v)}>
        <span className="tma-recent-title">Recent</span>
        <span className="tma-muted tma-recent-summary">
          {total} transaction{total === 1 ? '' : 's'}
          {latest ? ` · latest ${fmtDate(latest.tx_date)}` : ''}
        </span>
        <span className="tma-collapse-action">
          {open ? 'Hide ▾' : 'Open ▸'}</span>
      </button>
      {open && (
        <div id="tma-recent-body">
          {error && (
            <p className="tma-hint tma-recent-error" role="alert">
              {error}{' '}
              <button type="button" className="tma-secondary tma-recent-retry"
                onClick={() => fetchPage(page)}>↻ Retry</button>
            </p>)}
          {items.map((tx) => {
            const amt = txAmount(tx)
            const badge = fundingLabel(tx.funding)
            const label = badge && tx.funding !== 'wife_reimburse'
              ? badge : (tx.description || tx.tx_type)
            const locked = isReimbursementFunding(tx.funding)
            return (
              <div className="tma-grid-row" key={tx.id}>
                {locked ? (
                  <span className="tma-name">
                    {tx.funding === 'wife_reimburse_gift' ? '🎁'
                      : tx.funding === 'wife_reimburse_repay' ? '↩️'
                      : '🔴'}{' '}
                    {label}
                    {badge && tx.funding === 'wife_reimburse' && (
                      <span className="tma-reimb-badge">{badge}</span>)}
                    <small className="tma-muted">
                      {' '}· {fmtDate(tx.tx_date)}
                      {' '}· kelola dari Reimburse istri</small>
                  </span>
                ) : (
                <button type="button" className="tma-name tma-tx-open"
                  aria-label={`Edit transaction ${label}`}
                  onClick={() => onEdit(tx, amt)}>
                  {tx.tx_type === 'INCOME' ? '🟢'
                    : tx.tx_type === 'EXPENSE' ? '🔴' : '🔁'}{' '}
                  {label}
                  <small className="tma-muted">
                    {' '}· {fmtDate(tx.tx_date)} · tap to edit</small>
                </button>
                )}
                <span className="tma-actions">
                  <strong className={`tma-amt ${amt < 0 ? 'tma-neg' : 'tma-pos'}`}>
                    {idr(amt)}</strong>
                  {!locked && (
                  <button type="button" className="tma-del"
                    aria-label={`Delete transaction ${label}`}
                    onClick={() => remove(tx, amt)}>🗑️</button>
                  )}
                </span>
              </div>
            )
          })}
          {pages > 1 && (
            <nav className="tma-recent-pager" aria-label="Recent history pages">
              <button type="button" className="tma-secondary tma-pager-btn"
                aria-label="Previous page of recent transactions"
                disabled={loading || page <= 1}
                onClick={() => fetchPage(page - 1)}>‹ Prev</button>
              <span className="tma-muted" aria-live="polite">
                Page {page} / {pages}</span>
              <button type="button" className="tma-secondary tma-pager-btn"
                aria-label="Next page of recent transactions"
                disabled={loading || page >= pages}
                onClick={() => fetchPage(page + 1)}>Next ›</button>
            </nav>)}
        </div>)}
    </div>
  )
}
