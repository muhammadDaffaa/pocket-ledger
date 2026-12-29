// Transactions v2 (Fase 4, 29 Dec 2026): grouped by date with
// backend daily subtotals, search, account/category/type filters
// (read-only history params). Title clamps to 2 lines. Edit/delete
// reuse the existing App flows (Confirm sheet for delete).
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getFormData, getTransactionHistory,
  type RecentTransaction, type TransactionFilters,
} from '../api'
import { idr, signedIdr } from '../privacy'
import { fundingLabel, isReimbursementFunding } from '../reimbursement'
import { EmptyState } from '../components/core'
import { Icon } from '../components/icons'
import './fase4.css'

export const TX_PAGE_SIZE = 20

const fmtDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', {
        weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
}

export const txDisplayAmount = (tx: RecentTransaction) => {
  if (tx.tx_type === 'TRANSFER') {
    return Math.max(0, ...tx.movements.map((m) => Math.abs(m.balance_delta)))
  }
  const moved = tx.movements.reduce((a, m) => a + m.balance_delta, 0)
  if (moved !== 0) return moved
  const itemTotal = (tx.items ?? []).reduce((a, i) => a + i.amount, 0)
  return tx.tx_type === 'EXPENSE' && itemTotal > 0 ? -itemTotal : moved
}

const TYPE_LABEL: Record<string, string> = {
  EXPENSE: 'Expense', INCOME: 'Income', TRANSFER: 'Transfer',
  LIABILITY_REPAYMENT: 'Pay debt', BALANCE_CORRECTION: 'Correction',
}

export default function TransactionsV2({ initData, accounts,
  refreshSignal, onEdit, onDelete }: {
  initData: string
  accounts: { account_id: number; name: string }[]
  refreshSignal: number
  onEdit: (tx: RecentTransaction, amount: number) => void
  onDelete: (tx: RecentTransaction, amount: number) => Promise<boolean>
}) {
  const [items, setItems] = useState<RecentTransaction[]>([])
  const [subtotals, setSubtotals] = useState<
    Record<string, { income: number; expense: number; net: number }>>({})
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [q, setQ] = useState('')
  const [txType, setTxType] = useState('')
  const [accountId, setAccountId] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [categories, setCategories] = useState<
    { id: number; name: string; parent_category_id?: number | null }[]>([])
  const filtersRef = useRef<TransactionFilters>({})
  const debounce = useRef<number | undefined>(undefined)

  const load = useCallback(async (target: number,
    filters: TransactionFilters) => {
    setLoading(true)
    setError('')
    try {
      const result = await getTransactionHistory(
        initData, target, TX_PAGE_SIZE, filters)
      setItems(result.items)
      setTotal(result.total)
      setPage(result.page)
      setPages(result.pages)
      setSubtotals(Object.fromEntries(
        (result.daily_subtotals ?? []).map((d) => [d.tx_date, d])))
    } catch (e) {
      setError(e instanceof Error && e.message
        ? e.message : 'Failed to load transactions.')
    } finally {
      setLoading(false)
    }
  }, [initData])

  useEffect(() => { void load(1, filtersRef.current) },
    [load, refreshSignal])
  useEffect(() => {
    let live = true
    getFormData(initData)
      .then((d) => {
        if (live) setCategories(d.categories.filter(
          (c) => c.active !== false))
      })
      .catch(() => { /* filter list optional; list still works */ })
    return () => { live = false }
  }, [initData])

  const applyFilters = (next: TransactionFilters) => {
    filtersRef.current = next
    void load(1, next)
  }
  const currentFilters = (over: Partial<TransactionFilters> = {}) => ({
    q, txType,
    accountId: accountId ? Number(accountId) : null,
    categoryId: categoryId ? Number(categoryId) : null,
    ...over,
  })

  const groups: { date: string; rows: RecentTransaction[] }[] = []
  for (const tx of items) {
    const last = groups[groups.length - 1]
    if (last && last.date === tx.tx_date) last.rows.push(tx)
    else groups.push({ date: tx.tx_date, rows: [tx] })
  }
  const hasFilters = !!(q || txType || accountId || categoryId)

  return (
    <div className="pl2-tx-screen">
      <section className="pl2-card" aria-label="Transactions">
        <h2 className="pl2-card-title">Transactions</h2>
        <label className="pl2-search">
          <Icon name="search" size={18} />
          <input type="search" value={q} placeholder="Search transactions"
            aria-label="Search transactions"
            onChange={(e) => {
              const value = e.target.value
              setQ(value)
              window.clearTimeout(debounce.current)
              debounce.current = window.setTimeout(
                () => applyFilters(currentFilters({ q: value })), 300)
            }} />
        </label>
        <div className="pl2-filter-row">
          <label>Type
            <select value={txType} aria-label="Filter by type"
              onChange={(e) => {
                setTxType(e.target.value)
                applyFilters(currentFilters({ txType: e.target.value }))
              }}>
              <option value="">All types</option>
              <option value="EXPENSE">Expense</option>
              <option value="INCOME">Income</option>
              <option value="TRANSFER">Transfer</option>
              <option value="LIABILITY_REPAYMENT">Pay debt</option>
            </select></label>
          <label>Account
            <select value={accountId} aria-label="Filter by account"
              onChange={(e) => {
                setAccountId(e.target.value)
                applyFilters(currentFilters({
                  accountId: e.target.value ? Number(e.target.value) : null,
                }))
              }}>
              <option value="">All accounts</option>
              {accounts.map((a) => (
                <option key={a.account_id} value={a.account_id}>{a.name}</option>
              ))}
            </select></label>
          <label>Category
            <select value={categoryId} aria-label="Filter by category"
              onChange={(e) => {
                setCategoryId(e.target.value)
                applyFilters(currentFilters({
                  categoryId: e.target.value ? Number(e.target.value) : null,
                }))
              }}>
              <option value="">All categories</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.parent_category_id ? `— ${c.name}` : c.name}
                </option>
              ))}
            </select></label>
        </div>
        {hasFilters && (
          <button type="button" className="pl2-clear-filters"
            onClick={() => {
              setQ(''); setTxType(''); setAccountId(''); setCategoryId('')
              applyFilters({})
            }}>Clear filters · {total} result{total === 1 ? '' : 's'}</button>
        )}
        {error && (
          <p className="pl2-muted" role="alert">{error}{' '}
            <button type="button" className="pl2-clear-filters"
              onClick={() => void load(page, filtersRef.current)}>
              Retry</button></p>
        )}
        {loading && items.length === 0
          ? <p className="pl2-muted" role="status">Loading transactions…</p>
          : items.length === 0
            ? <EmptyState
                title={hasFilters ? 'No matching transactions'
                  : 'No transactions yet'}
                hint={hasFilters
                  ? 'Try a different search or clear the filters.'
                  : 'Tap Add to record your first transaction.'} />
            : groups.map((group) => {
              const sub = subtotals[group.date]
              return (
                <div key={group.date} className="pl2-tx-group">
                  <h3 className="pl2-tx-date">
                    <span>{fmtDate(group.date)}</span>
                    {sub && (
                      <span className={sub.net < 0 ? 'pl2-neg' : 'pl2-pos'}>
                        {signedIdr(sub.net)}
                        <small> in {idr(sub.income)} · out {idr(sub.expense)}</small>
                      </span>
                    )}
                  </h3>
                  {group.rows.map((tx) => {
                    const amt = txDisplayAmount(tx)
                    const badge = fundingLabel(tx.funding)
                    const label = badge && tx.funding !== 'wife_reimburse'
                      ? badge : (tx.description || TYPE_LABEL[tx.tx_type]
                        || tx.tx_type)
                    const locked = isReimbursementFunding(tx.funding)
                    const accountNames = [...new Set(
                      tx.movements.map((m) => m.account))].join(' → ')
                    const categoryName = tx.items?.[0]?.category
                      ?? tx.allocation_category ?? null
                    return (
                      <div className="pl2-tx-row" key={tx.id}>
                        {locked
                          ? (
                            <span className="pl2-tx-main">
                              <strong className="pl2-tx-title">{label}</strong>
                              <small>Expense · manage it from Wife reimbursement</small>
                            </span>
                          ) : (
                            <button type="button" className="pl2-tx-main pl2-tx-open"
                              aria-label={`Edit transaction ${label}`}
                              onClick={() => onEdit(tx, amt)}>
                              <strong className="pl2-tx-title">{label}</strong>
                              <small>
                                {TYPE_LABEL[tx.tx_type] ?? tx.tx_type}
                                {categoryName ? ` · ${categoryName}` : ''}
                                {accountNames ? ` · ${accountNames}` : ''}
                              </small>
                            </button>
                          )}
                        <strong className={`pl2-tx-amt ${tx.tx_type === 'TRANSFER' ? '' : tx.tx_type === 'EXPENSE' || amt < 0 ? 'pl2-neg' : tx.tx_type === 'INCOME' || amt > 0 ? 'pl2-pos' : ''}`}>
                          {tx.tx_type === 'TRANSFER' ? idr(amt) : signedIdr(amt)}
                        </strong>
                        {!locked && (
                          <button type="button" className="pl2-icon-btn"
                            aria-label={`Delete transaction ${label}`}
                            onClick={async () => {
                              const done = await onDelete(tx, amt)
                              if (done) void load(page, filtersRef.current)
                            }}>
                            <Icon name="trash" size={18} />
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              )
            })}
        {pages > 1 && (
          <nav className="pl2-pager" aria-label="Transaction pages">
            <button type="button" disabled={loading || page <= 1}
              aria-label="Previous page"
              onClick={() => void load(page - 1, filtersRef.current)}>
              Previous</button>
            <span aria-live="polite">Page {page} / {pages}</span>
            <button type="button" disabled={loading || page >= pages}
              aria-label="Next page"
              onClick={() => void load(page + 1, filtersRef.current)}>
              Next</button>
          </nav>
        )}
      </section>
    </div>
  )
}
