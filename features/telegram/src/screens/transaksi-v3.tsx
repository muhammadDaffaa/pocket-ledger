// Transaksi v3 (rebuild Fase 4, 30 Dec 2026): mockup v3 = spec.
// Grup per tanggal, cari, filter chip (tipe/akun/kategori),
// koreksi saldo disembunyikan default (toggle untuk tampil),
// hapus lewat swipe kiri -> Hapus -> sheet konfirmasi App
// (atau tap baris -> sheet ubah -> Hapus). API sama persis
// dengan transactions-v2: getTransactionHistory + getFormData,
// onEdit/onDelete dari App (DELETE + Confirm tidak berubah).
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getFormData, getTransactionHistory,
  type RecentTransaction, type TransactionFilters,
} from '../api'
import { idr, signedIdr } from '../privacy'
import { fundingLabel, isReimbursementFunding } from '../reimbursement'
import { Icon } from '../components/icons'
import { CategoryChip } from '../category-visual'
import './transaksi-v3.css'

export const TX_PAGE_SIZE = 20
const SWIPE_OPEN = -88

const fmtDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', {
        weekday: 'long', day: 'numeric', month: 'short',
        year: 'numeric', timeZone: 'UTC' })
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
  LIABILITY_REPAYMENT: 'Repay debt', BALANCE_CORRECTION: 'Balance correction',
}
const TYPE_CHIPS: { id: string; label: string }[] = [
  { id: '', label: 'All' },
  { id: 'EXPENSE', label: 'Expense' },
  { id: 'INCOME', label: 'Income' },
  { id: 'TRANSFER', label: 'Transfer' },
  { id: 'LIABILITY_REPAYMENT', label: 'Repay debt' },
]

function TxRow({ tx, onEdit, onDelete }: {
  tx: RecentTransaction
  onEdit: (tx: RecentTransaction, amount: number) => void
  onDelete: (tx: RecentTransaction, amount: number) => Promise<boolean>
}) {
  const amt = txDisplayAmount(tx)
  const badge = fundingLabel(tx.funding)
  const label = badge && tx.funding !== 'wife_reimburse'
    ? badge : (tx.description || TYPE_LABEL[tx.tx_type] || tx.tx_type)
  const locked = isReimbursementFunding(tx.funding)
  const accountNames = [...new Set(
    tx.movements.map((m) => m.account))].join(' → ')
  const categoryName = tx.items?.[0]?.category
    ?? tx.allocation_category ?? null
  const [dx, setDx] = useState(0)
  const startX = useRef<number | null>(null)
  const startDx = useRef(0)
  const moved = useRef(false)
  const open = dx <= SWIPE_OPEN / 2

  const main = (
    <>
      <span className="v3-tx-title">{label}</span>
      <small>
        {locked
          ? 'Expense · manage from Wife reimbursement'
          : [TYPE_LABEL[tx.tx_type] ?? tx.tx_type, categoryName,
              accountNames].filter(Boolean).join(' · ')}
      </small>
    </>
  )
  const amount = (
    <b className={tx.tx_type === 'TRANSFER' ? ''
      : tx.tx_type === 'EXPENSE' || amt < 0 ? 'v3-neg'
      : tx.tx_type === 'INCOME' || amt > 0 ? 'v3-pos' : ''}>
      {tx.tx_type === 'TRANSFER' ? idr(amt) : signedIdr(amt)}
    </b>
  )
  if (locked) {
    return (
      <div className="v3-tx-row">
        <CategoryChip size={40} name={categoryName ?? label} />
        <span className="v3-row-main">{main}</span>{amount}
      </div>
    )
  }
  return (
    <div className="v3-tx-swipe">
      <button type="button" className="v3-tx-delete"
        aria-label={`Delete transaction ${label}`}
        tabIndex={open ? 0 : -1} aria-hidden={!open}
        onClick={async () => {
          setDx(0)
          await onDelete(tx, amt)
        }}>
        <Icon name="trash" size={18} /> Delete
      </button>
      <div className="v3-tx-row v3-tx-front"
        style={{ transform: `translateX(${dx}px)` }}
        onPointerDown={(e) => {
          startX.current = e.clientX; startDx.current = dx
          moved.current = false
        }}
        onPointerMove={(e) => {
          if (startX.current === null) return
          const delta = e.clientX - startX.current
          if (Math.abs(delta) > 8) moved.current = true
          setDx(Math.max(SWIPE_OPEN, Math.min(0,
            startDx.current + delta)))
        }}
        onPointerUp={() => {
          startX.current = null
          setDx((v) => (v <= SWIPE_OPEN / 2 ? SWIPE_OPEN : 0))
        }}
        onPointerCancel={() => {
          startX.current = null
          setDx((v) => (v <= SWIPE_OPEN / 2 ? SWIPE_OPEN : 0))
        }}>
        <CategoryChip size={40} name={categoryName ?? label} />
        <button type="button" className="v3-row-main v3-tx-open"
          aria-label={`Edit transaction ${label}`}
          onClick={() => {
            if (moved.current) { moved.current = false; return }
            if (open) { setDx(0); return }
            onEdit(tx, amt)
          }}>
          {main}
        </button>
        {amount}
      </div>
    </div>
  )
}

export default function TransaksiV3({ initData, accounts,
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
  const [parentCatId, setParentCatId] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [showCorrection, setShowCorrection] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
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
        ? e.message : 'Transactions could not be loaded.')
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
      .catch(() => { /* daftar filter opsional; list tetap jalan */ })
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
    startDate: startDate || undefined,
    endDate: endDate || undefined,
    ...over,
  })
  const clearAll = () => {
    setQ(''); setTxType(''); setAccountId('')
    setCategoryId(''); setParentCatId('')
    setStartDate(''); setEndDate(''); setShowCorrection(false)
    applyFilters({})
  }

  const hiddenCorrection = items.filter(
    (t) => t.tx_type === 'BALANCE_CORRECTION').length
  const visible = showCorrection ? items
    : items.filter((t) => t.tx_type !== 'BALANCE_CORRECTION')
  const groups: { date: string; rows: RecentTransaction[] }[] = []
  for (const tx of visible) {
    const last = groups[groups.length - 1]
    if (last && last.date === tx.tx_date) last.rows.push(tx)
    else groups.push({ date: tx.tx_date, rows: [tx] })
  }
  const hasFilters = !!(q || txType || accountId || categoryId
    || startDate || endDate)

  return (
    <div className="v3-tx">
      <h1 className="v3-halo">Transactions</h1>
      <section className="v3-card" aria-label="Transactions">
        <label className="v3-search">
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
        <div className="v3-chip-row v3-filter-bar" role="group"
          aria-label="Transaction type">
          {TYPE_CHIPS.map((c) => (
            <button key={c.id || 'all'} type="button"
              className={`v3-chip${txType === c.id ? ' on' : ''}`}
              aria-pressed={txType === c.id}
              onClick={() => {
                setTxType(c.id)
                applyFilters(currentFilters({ txType: c.id }))
              }}>{c.label}</button>
          ))}
          <button type="button"
            className={`v3-chip${accountId || categoryId || startDate
              || endDate || showCorrection ? ' on' : ''}`}
            aria-expanded={filtersOpen}
            onClick={() => setFiltersOpen(true)}>
            Filters{[accountId, categoryId, startDate || endDate]
              .filter(Boolean).length
              ? ` (${[accountId, categoryId, startDate || endDate]
                  .filter(Boolean).length})`
              : ''}
          </button>
          {hasFilters && (
            <button type="button" className="v3-chip"
              onClick={clearAll}>Clear · {total}</button>
          )}
        </div>
        {filtersOpen && (
          <div className="v3-sheet-backdrop" role="dialog"
            aria-modal="true" aria-label="Transaction filters"
            onClick={() => setFiltersOpen(false)}>
            <div className="v3-sheet v3-filter-sheet"
              onClick={(e) => e.stopPropagation()}>
              <div className="v3-sheet-head">
                <div className="v3-sheet-grip" />
                <button type="button" className="v3-icon-btn"
                  aria-label="Close filters"
                  onClick={() => setFiltersOpen(false)}>×</button>
              </div>
              <div className="v3-sheet-body">
                <h2>Filters</h2>
                <label className="v3-filter-field">Account
                  <select value={accountId} aria-label="Filter by account"
                    onChange={(e) => {
                      setAccountId(e.target.value)
                      applyFilters(currentFilters({
                        accountId: e.target.value
                          ? Number(e.target.value) : null }))
                    }}>
                    <option value="">All accounts</option>
                    {accounts.map((a) => (
                      <option key={a.account_id} value={a.account_id}>
                        {a.name}</option>
                    ))}
                  </select>
                </label>
                {categories.length > 0 && (<>
                  <label className="v3-filter-field">Category
                    <select value={parentCatId}
                      aria-label="Filter by category"
                      onChange={(e) => {
                        setParentCatId(e.target.value)
                        setCategoryId(e.target.value)
                        applyFilters(currentFilters({
                          categoryId: e.target.value
                            ? Number(e.target.value) : null }))
                      }}>
                      <option value="">All categories</option>
                      {categories.filter((c) => !c.parent_category_id)
                        .map((c) => (
                          <option key={c.id} value={c.id}>{c.name}</option>
                        ))}
                    </select>
                  </label>
                  <label className="v3-filter-field">Subcategory
                    <select
                      value={categoryId && categoryId !== parentCatId
                        ? categoryId : ''}
                      aria-label="Filter by subcategory"
                      disabled={!parentCatId}
                      onChange={(e) => {
                        const id = e.target.value || parentCatId
                        setCategoryId(id)
                        applyFilters(currentFilters({
                          categoryId: id ? Number(id) : null }))
                      }}>
                      <option value="">All subcategories</option>
                      {categories.filter((c) =>
                        String(c.parent_category_id) === parentCatId)
                        .map((c) => (
                          <option key={c.id} value={c.id}>{c.name}</option>
                        ))}
                    </select>
                  </label>
                </>)}
                <div className="v3-filter-dates">
                  <label className="v3-filter-field">From
                    <input type="date" value={startDate}
                      max={endDate || undefined}
                      aria-label="Filter start date"
                      onChange={(e) => {
                        setStartDate(e.target.value)
                        applyFilters(currentFilters({
                          startDate: e.target.value || undefined }))
                      }} />
                  </label>
                  <label className="v3-filter-field">To
                    <input type="date" value={endDate}
                      min={startDate || undefined}
                      aria-label="Filter end date"
                      onChange={(e) => {
                        setEndDate(e.target.value)
                        applyFilters(currentFilters({
                          endDate: e.target.value || undefined }))
                      }} />
                  </label>
                </div>
                <div className="v3-chip-row">
                  <button type="button"
                    className={`v3-chip${showCorrection ? ' on' : ''}`}
                    aria-pressed={showCorrection}
                    onClick={() => setShowCorrection((v) => !v)}>
                    {showCorrection
                      ? 'Hide balance corrections'
                      : `Show balance corrections${
                          hiddenCorrection > 0
                            ? ` (${hiddenCorrection})` : ''}`}
                  </button>
                  {hasFilters && (
                    <button type="button" className="v3-chip"
                      onClick={clearAll}>
                      Clear filters · {total} results</button>
                  )}
                </div>
                <button type="button" className="v3-chip on"
                  onClick={() => setFiltersOpen(false)}>
                  Done · {total} results</button>
              </div>
            </div>
          </div>
        )}
        {error && (
          <p className="v3-note" role="alert">{error}{' '}
            <button type="button" className="v3-chip"
              onClick={() => void load(page, filtersRef.current)}>
              Try again</button></p>
        )}
        {loading && items.length === 0
          ? <p className="v3-note" role="status">Loading transactions…</p>
          : visible.length === 0
            ? <p className="v3-note">
                {items.length > 0
                  ? 'Every transaction on this page is a balance correction. '
                    + 'Tap “Show balance corrections” to see them.'
                  : hasFilters
                    ? 'No matching transactions. '
                      + 'Try a different search or clear the filters.'
                    : 'No transactions yet. Tap + to record '
                      + 'your first transaction.'}
              </p>
            : groups.map((group) => {
              const sub = subtotals[group.date]
              return (
                <div key={group.date} className="v3-tx-group">
                  <h2 className="v3-tx-date">
                    <span>{fmtDate(group.date)}</span>
                    {sub && (
                      <span className={sub.net < 0 ? 'v3-neg' : 'v3-pos'}>
                        {signedIdr(sub.net)}
                        <small>in {idr(sub.income)} · out{' '}
                          {idr(sub.expense)}</small>
                      </span>
                    )}
                  </h2>
                  {group.rows.map((tx) => (
                    <TxRow key={tx.id} tx={tx} onEdit={onEdit}
                      onDelete={async (t, amt) => {
                        const done = await onDelete(t, amt)
                        if (done) void load(page, filtersRef.current)
                        return done
                      }} />
                  ))}
                </div>
              )
            })}
        {pages > 1 && (
          <nav className="v3-pager" aria-label="Transaction pages">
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
