import { useEffect, useRef, useState } from 'react'
import {
  getTransactionHistory, type RecentTransaction,
} from './api'
import { idr } from './privacy'
import { fundingLabel, isReimbursementFunding } from './reimbursement'
import { BrandLogo, Button, EmptyState, Pill } from './components'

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
    return <EmptyState icon="📭" title="No transactions yet." />
  }

  return (
    <div className="pl-recent">
      <button type="button" className="pl-recent-head"
        aria-expanded={open} aria-controls="pl-recent-body"
        aria-label={open ? 'Hide recent transactions'
          : 'Show recent transactions'}
        onClick={() => setOpen((v) => !v)}>
        <span className="pl-recent-title">Recent</span>
        <span className="pl-muted pl-recent-summary">
          {total} transaction{total === 1 ? '' : 's'}
          {latest ? ` · latest ${fmtDate(latest.tx_date)}` : ''}
        </span>
        <span className="pl-home-collapse-action">
          {open ? 'Close ▾' : 'Open ▸'}</span>
      </button>
      {open && (
        <div id="pl-recent-body">
          <p className="pl-hint pl-muted">Tap a transaction to edit ✏️</p>
          {error && (
            <p className="pl-hint pl-recent-error" role="alert">
              {error}{' '}
              <Button variant="secondary" className="pl-recent-retry"
                onClick={() => fetchPage(page)}>↻ Retry</Button>
            </p>)}
          {items.map((tx, idx) => {
            const amt = txAmount(tx)
            const showDate = idx === 0
              || items[idx - 1].tx_date !== tx.tx_date
            const badge = fundingLabel(tx.funding)
            const label = badge && tx.funding !== 'wife_reimburse'
              ? badge : (tx.description || tx.tx_type)
            const locked = isReimbursementFunding(tx.funding)
            return (<div key={tx.id}>
              {showDate && (
                <h3 className="pl-tx-date-head">{fmtDate(tx.tx_date)}</h3>)}
              <div className="pl-row pl-recent-row">
                {locked ? (
                  <span className="pl-row-main pl-recent-name">
                    {tx.funding === 'wife_reimburse_gift' ? '🎁'
                      : tx.funding === 'wife_reimburse_repay' ? '↩️'
                      : '🔴'}{' '}
                    {label}
                    {badge && tx.funding === 'wife_reimburse' && (
                      <Pill tone="warn">{badge}</Pill>)}
                    <small className="pl-row-sub">
                      <span className="pl-tx-type">Expense</span>
                      {', manage it from Wife reimbursement'}</small>
                  </span>
                ) : (<>
                {tx.movements[0]?.account && (
                  <BrandLogo name={tx.movements[0].account} size={32} decorative />)}
                <button type="button" className="pl-row-main pl-tx-open"
                  aria-label={`Edit transaction ${label}`}
                  onClick={() => onEdit(tx, amt)}>
                  {tx.tx_type === 'INCOME' ? '🟢'
                    : tx.tx_type === 'EXPENSE' ? '🔴' : '🔁'}{' '}
                  {label}
                  <small className="pl-row-sub">
                    <span className="pl-tx-type">
                      {tx.tx_type === 'INCOME' ? 'Income'
                        : tx.tx_type === 'EXPENSE' ? 'Expense'
                        : tx.tx_type === 'TRANSFER' ? 'Transfer'
                        : 'Repay'}</span>
</small>
                </button>
                </>)}
                <span className="pl-row-actions">
                  <strong className={`pl-amt ${amt < 0 ? 'pl-neg' : 'pl-pos'}`}>
                    {idr(amt)}</strong>
                  {!locked && (
                  <button type="button" className="pl-icon-btn"
                    aria-label={`Delete transaction ${label}`}
                    onClick={() => remove(tx, amt)}>🗑️</button>
                  )}
                </span>
              </div>
              </div>)
          })}
          {pages > 1 && (
            <nav className="pl-recent-pager" aria-label="Recent history pages">
              <Button variant="secondary" className="pl-pager-btn"
                aria-label="Previous page of recent transactions"
                disabled={loading || page <= 1}
                onClick={() => fetchPage(page - 1)}>‹ Prev</Button>
              <span className="pl-muted" aria-live="polite">
                Page {page} / {pages}</span>
              <Button variant="secondary" className="pl-pager-btn"
                aria-label="Next page of recent transactions"
                disabled={loading || page >= pages}
                onClick={() => fetchPage(page + 1)}>Next ›</Button>
            </nav>)}
        </div>)}
    </div>
  )
}
