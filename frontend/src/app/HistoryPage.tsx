import { useEffect, useMemo, useRef, useState } from 'react'
import { Pencil, Trash2, X } from 'lucide-react'
import { getJson } from '../api/client'
import type {
  AccountResponse,
  CategoryResponse,
  DeletePreview,
  TransactionActivityEvent,
  TransactionHistoryItem,
  TransactionHistoryResponse,
} from '../types/api'
import { Dialog } from '../components/ui/Dialog'

function formatIdr(amount: number): string {
  return new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0,
  }).format(amount)
}

function formatDate(dateValue: string): string {
  return new Date(`${dateValue}T00:00:00`).toLocaleDateString('id-ID', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function formatActivityTimestamp(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('id-ID', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function transactionSemantic(transactionType: TransactionHistoryItem['tx_type']): string {
  if (transactionType === 'INCOME') return 'income'
  if (transactionType === 'EXPENSE') return 'expense'
  if (transactionType === 'BALANCE_CORRECTION') return 'correction'
  return 'transfer'
}

function transactionAmount(transaction: TransactionHistoryItem): number {
  if (transaction.items.length) {
    return transaction.items.reduce((sum, item) => sum + item.amount, 0)
  }
  return transaction.movements[0] ? Math.abs(transaction.movements[0].balance_delta) : 0
}

function transactionTitle(transaction: TransactionHistoryItem): string {
  return transaction.counterparty
    || transaction.description
    || transaction.items[0]?.category
    || 'Transaction'
}

export function HistoryPage() {
  const [params, setParams] = useState(() => new URLSearchParams(window.location.search))
  const [data, setData] = useState<TransactionHistoryResponse | null>(null)
  const [accounts, setAccounts] = useState<AccountResponse[]>([])
  const [categories, setCategories] = useState<CategoryResponse[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<TransactionHistoryItem | null>(null)
  const [preview, setPreview] = useState<DeletePreview | null>(null)
  const [deleteError, setDeleteError] = useState('')
  const [retryKey, setRetryKey] = useState(0)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const filterTriggerRef = useRef<HTMLButtonElement>(null)
  const filterSheetCloseRef = useRef<HTMLButtonElement>(null)
  const [activities, setActivities] = useState<TransactionActivityEvent[]>([])
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [editError, setEditError] = useState('')
  const [editDate, setEditDate] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [deleteConfirmMode, setDeleteConfirmMode] = useState<'NORMAL' | 'BOTH' | null>(null)
  const [editAmount, setEditAmount] = useState('')
  const [editCategoryId, setEditCategoryId] = useState('')
  const [editAccountId, setEditAccountId] = useState('')
  const [editDestinationId, setEditDestinationId] = useState('')
  const detailRef = useRef<HTMLElement>(null)
  const detailTriggerRef = useRef<HTMLButtonElement | null>(null)

  useEffect(() => {
    Promise.all([
      getJson<AccountResponse[]>('/api/v1/accounts'),
      getJson<CategoryResponse[]>('/api/v1/categories'),
    ]).then(([accountRows, categoryRows]) => {
      setAccounts(accountRows)
      setCategories(categoryRows)
    }).catch(() => undefined)
  }, [])

  useEffect(() => {
    setLoading(true)
    setError('')
    getJson<TransactionHistoryResponse>(`/api/v1/transactions/history?${params.toString()}`)
      .then(setData)
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : 'History unavailable'))
      .finally(() => setLoading(false))
  }, [params, retryKey])

  useEffect(() => {
    window.history.replaceState({}, '', `/ui-shell/history${params.size ? `?${params.toString()}` : ''}`)
  }, [params])

  useEffect(() => {
    if (!filtersOpen) return
    filterSheetCloseRef.current?.focus()
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setFiltersOpen(false)
        filterTriggerRef.current?.focus()
      }
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [filtersOpen])

  useEffect(() => {
    if (!selected) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeDetail()
    }
    detailRef.current?.querySelector<HTMLButtonElement>('.ledger-drawer-close')?.focus()
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [selected])

  const activeFilters = useMemo(() => {
    const labels: string[] = []
    if (params.get('tx_type')) labels.push(params.get('tx_type')!.toLowerCase())
    if (params.get('search')) labels.push(`Search: ${params.get('search')}`)
    if (params.get('start_date')) labels.push(`From ${params.get('start_date')}`)
    if (params.get('end_date')) labels.push(`To ${params.get('end_date')}`)
    if (params.get('account_id')) {
      labels.push(accounts.find((row) => String(row.id) === params.get('account_id'))?.name || 'Account')
    }
    if (params.get('category_id')) {
      labels.push(categories.find((row) => String(row.id) === params.get('category_id'))?.name || 'Category')
    }
    return labels
  }, [params, accounts, categories])

  const activeFilterKeys = useMemo(() => {
    return ['tx_type', 'start_date', 'end_date', 'account_id', 'category_id'].filter((key) => Boolean(params.get(key)))
  }, [params])

  const clearFilter = (key: string) => {
    const next = new URLSearchParams(params)
    next.delete(key)
    next.set('page', '1')
    setParams(next)
  }

  const clearAllFilters = () => {
    setParams(new URLSearchParams({
      ...(params.get('search') ? { search: params.get('search')! } : {}),
      ...(params.get('date_sort') ? { date_sort: params.get('date_sort')! } : {}),
    }))
  }

  const updateParam = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key !== 'page') next.set('page', '1')
    setParams(next)
  }

  const openDetail = async (transaction: TransactionHistoryItem) => {
    detailTriggerRef.current = document.activeElement instanceof HTMLButtonElement
      ? document.activeElement
      : null
    setSelected(transaction)
    setPreview(null)
    setDeleteError('')
    setActivities([])
    try {
      const activityResponse = await getJson<TransactionActivityEvent[]>(
        `/api/v1/transactions/${transaction.id}/activity?limit=100`,
      )
      setActivities(activityResponse)
    } catch {
      setActivities([])
    }
    try {
      const response = await fetch(`/api/v1/transactions/${transaction.id}/delete-preview`, {
        headers: { Accept: 'application/json' },
      })
      if (response.ok) setPreview(await response.json())
    } catch {
      setDeleteError('Delete preview unavailable')
    }
  }

  const closeDetail = () => {
    setSelected(null)
    setPreview(null)
    setDeleteError('')
    setActivities([])
    setEditing(false)
    setEditError('')
    setSaving(false)
    window.setTimeout(() => detailTriggerRef.current?.focus(), 0)
  }

  const deleteTransaction = async (mode = 'NORMAL') => {
    if (!selected) return
    setDeleteError('')
    const deletePayload = preview?.has_balance_correction
      ? {
          mode,
          expected_correction_id: preview.correction_id,
          expected_referenced_transaction_id: preview.referenced_transaction_id,
          expected_related_movement_id: preview.related_movement_id,
        }
      : { mode }
    try {
      const response = await fetch(`/api/v1/transactions/${selected.id}`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(deletePayload),
      })
      const responsePayload = await response.json().catch(() => ({}))
      if (!response.ok) {
        setDeleteError(responsePayload.detail?.message || responsePayload.message || 'Delete could not be completed')
        return
      }
      closeDetail()
      setRetryKey((value) => value + 1)
    } catch {
      setDeleteError('Delete could not be completed')
    }
  }

  const beginEdit = () => {
    if (!selected) return
    setEditDate(selected.tx_date)
    setEditDescription(selected.description || '')
    setEditAmount(String(transactionAmount(selected)))
    setEditCategoryId(selected.items[0] ? String(selected.items[0].category_id) : '')
    setEditAccountId(selected.movements.find((movement) => movement.role === 'SOURCE')?.account_id.toString() || '')
    setEditDestinationId(selected.movements.find((movement) => movement.role === 'DESTINATION')?.account_id.toString() || '')
    setEditError('')
    setEditing(true)
  }

  const cancelEdit = () => {
    setEditing(false)
    setEditError('')
  }

  const saveEdit = async () => {
    if (!selected || saving) return
    setSaving(true)
    setEditError('')
    const amount = Number(editAmount)
    if (!Number.isInteger(amount) || amount <= 0 || !editDate) {
      setEditError('Date and a positive whole-Rupiah amount are required.')
      setSaving(false)
      return
    }

    let payload: {
      expected_edit_token: string | undefined
      tx_date: string
      description: string | null
      mode?: string
      budget_period_id?: number | null
      counterparty?: string | null
      items?: Array<{ category_id: number; amount: number; description: string | null }>
      payments?: Array<{ account_id: number; amount: number }>
      destination_account_id?: number
      received_amount?: number
      source_account_id?: number
      amount?: number
    } = {
      expected_edit_token: selected.edit_token,
      tx_date: editDate,
      description: editDescription || null,
    }
    if (selected.tx_type === 'EXPENSE') {
      if (!editCategoryId || !editAccountId) {
        setEditError('Category and payment account are required.')
        setSaving(false)
        return
      }
      payload = {
        ...payload,
        mode: 'EXPENSE',
        budget_period_id: selected.budget_period_id,
        counterparty: selected.counterparty,
        items: [{ category_id: Number(editCategoryId), amount, description: editDescription || null }],
        payments: [{ account_id: Number(editAccountId), amount }],
      }
    } else if (selected.tx_type === 'INCOME') {
      if (!editDestinationId) {
        setEditError('Destination account is required.')
        setSaving(false)
        return
      }
      payload = {
        ...payload,
        mode: 'INCOME',
        destination_account_id: Number(editDestinationId),
        received_amount: amount,
        counterparty: selected.counterparty,
        items: selected.items.map((item) => ({
          category_id: item.category_id,
          amount,
          description: item.description,
        })),
      }
    } else if (selected.tx_type === 'TRANSFER') {
      const source = selected.movements.filter((movement) => movement.role === 'SOURCE')
      const destination = selected.movements.filter((movement) => movement.role === 'DESTINATION')
      if (source.length !== 1 || destination.length !== 1) {
        setEditError('This transfer topology is not supported by the edit contract.')
        setSaving(false)
        return
      }
      payload = {
        ...payload,
        mode: 'TRANSFER',
        source_account_id: source[0].account_id,
        destination_account_id: destination[0].account_id,
        amount,
      }
    } else {
      setEditError('This transaction type is not supported for editing.')
      setSaving(false)
      return
    }

    try {
      const response = await fetch(`/api/v1/transactions/${selected.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      })
      const result = await response.json().catch(() => ({}))
      if (!response.ok) {
        const message = result.detail?.message || result.message || result.detail || 'Edit could not be completed'
        setEditError(typeof message === 'string' ? message : 'Edit could not be completed')
        return
      }
      setEditing(false)
      setSelected(null)
      setRetryKey((value) => value + 1)
    } catch {
      setEditError('Network error. No edit was confirmed.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="ledger-shell">
      <header className="ledger-header">
        <div>
          <p className="app-eyebrow">ACTUAL-DATE LEDGER</p>
          <h1>Transaction history</h1>
        </div>
        <a className="app-button app-button-primary" href="/transactions/new">Add transaction</a>
      </header>

      <div className="ledger-mobile-search-row">
        <label>
          <span>Search transactions</span>
          <input
            value={params.get('search') || ''}
            onChange={(event) => updateParam('search', event.target.value)}
            placeholder="Search transactions..."
          />
        </label>
        <button
          ref={filterTriggerRef}
          type="button"
          aria-expanded={filtersOpen}
          aria-label={`Filters${activeFilterKeys.length ? ` (${activeFilterKeys.length})` : ''}`}
          onClick={() => setFiltersOpen(true)}
        >
          Filters{activeFilterKeys.length ? ` (${activeFilterKeys.length})` : ''}
        </button>
      </div>

      <section className="ledger-filter-bar" aria-label="History filters">
        <label>Search
          <input value={params.get('search') || ''} onChange={(event) => updateParam('search', event.target.value)} placeholder="Description or merchant" />
        </label>
        <label>Type
          <select value={params.get('tx_type') || ''} onChange={(event) => updateParam('tx_type', event.target.value)}>
            <option value="">All</option>
            <option value="INCOME">Income</option>
            <option value="EXPENSE">Expense</option>
            <option value="TRANSFER">Transfer</option>
          </select>
        </label>
        <label>From
          <input type="date" value={params.get('start_date') || ''} onChange={(event) => updateParam('start_date', event.target.value)} />
        </label>
        <label>To
          <input type="date" value={params.get('end_date') || ''} onChange={(event) => updateParam('end_date', event.target.value)} />
        </label>
        <label>Account
          <select value={params.get('account_id') || ''} onChange={(event) => updateParam('account_id', event.target.value)}>
            <option value="">All accounts</option>
            {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
          </select>
        </label>
        <label>Category
          <select value={params.get('category_id') || ''} onChange={(event) => updateParam('category_id', event.target.value)}>
            <option value="">All categories</option>
            {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
          </select>
        </label>
        <label>Sort
          <select value={params.get('date_sort') || 'desc'} onChange={(event) => updateParam('date_sort', event.target.value)}>
            <option value="desc">Newest first</option>
            <option value="asc">Oldest first</option>
          </select>
        </label>
        <button type="button" className="ledger-reset" onClick={() => setParams(new URLSearchParams())}>Reset</button>
      </section>

      {activeFilters.length > 0 && (
        <div className="ledger-active-filters" aria-label="Active filters">
          {[
            params.get('tx_type') ? { key: 'tx_type', label: params.get('tx_type')!.toLowerCase() } : null,
            params.get('start_date') ? { key: 'start_date', label: `From ${params.get('start_date')}` } : null,
            params.get('end_date') ? { key: 'end_date', label: `To ${params.get('end_date')}` } : null,
            params.get('account_id') ? {
              key: 'account_id',
              label: accounts.find((row) => String(row.id) === params.get('account_id'))?.name || 'Account',
            } : null,
            params.get('category_id') ? {
              key: 'category_id',
              label: categories.find((row) => String(row.id) === params.get('category_id'))?.name || 'Category',
            } : null,
          ].filter((chip): chip is { key: string; label: string } => chip !== null).map((chip) => (
            <button type="button" key={chip.key} onClick={() => clearFilter(chip.key)} aria-label={`Remove ${chip.label} filter`}>
              {chip.label} ×
            </button>
          ))}
          {activeFilterKeys.length > 0 && <button type="button" className="ledger-clear-all" onClick={clearAllFilters}>Clear all</button>}
        </div>
      )}

      {filtersOpen && (
        <div className="ledger-filter-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) {
            setFiltersOpen(false)
            filterTriggerRef.current?.focus()
          }
        }}>
          <section className="ledger-filter-sheet" role="dialog" aria-modal="true" aria-label="History filters">
            <header>
              <h2>Filters{activeFilterKeys.length ? ` (${activeFilterKeys.length})` : ''}</h2>
              <button ref={filterSheetCloseRef} type="button" aria-label="Close filters" onClick={() => {
                setFiltersOpen(false)
                filterTriggerRef.current?.focus()
              }}><X size={18} aria-hidden="true" /></button>
            </header>
            <div className="ledger-filter-sheet-fields">
              <label>Type
                <select value={params.get('tx_type') || ''} onChange={(event) => updateParam('tx_type', event.target.value)}>
                  <option value="">All</option>
                  <option value="INCOME">Income</option>
                  <option value="EXPENSE">Expense</option>
                  <option value="TRANSFER">Transfer</option>
                </select>
              </label>
              <label>From
                <input type="date" value={params.get('start_date') || ''} onChange={(event) => updateParam('start_date', event.target.value)} />
              </label>
              <label>To
                <input type="date" value={params.get('end_date') || ''} onChange={(event) => updateParam('end_date', event.target.value)} />
              </label>
              <label>Account
                <select value={params.get('account_id') || ''} onChange={(event) => updateParam('account_id', event.target.value)}>
                  <option value="">All accounts</option>
                  {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                </select>
              </label>
              <label>Category
                <select value={params.get('category_id') || ''} onChange={(event) => updateParam('category_id', event.target.value)}>
                  <option value="">All categories</option>
                  {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                </select>
              </label>
              <label>Sort
                <select value={params.get('date_sort') || 'desc'} onChange={(event) => updateParam('date_sort', event.target.value)}>
                  <option value="desc">Newest first</option>
                  <option value="asc">Oldest first</option>
                </select>
              </label>
            </div>
            <footer>
              <button type="button" onClick={() => setParams(new URLSearchParams({
                ...(params.get('search') ? { search: params.get('search')! } : {}),
              }))}>Reset</button>
              <button type="button" onClick={() => {
                setFiltersOpen(false)
                filterTriggerRef.current?.focus()
              }}>Done</button>
            </footer>
          </section>
        </div>
      )}

      {loading && <div className="ledger-state" role="status">Loading transactions...</div>}
      {!loading && error && (
        <div className="ledger-state ledger-error" role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => setRetryKey((value) => value + 1)}>Retry</button>
        </div>
      )}
      {!loading && !error && data?.items.length === 0 && (
        <div className="ledger-state"><strong>No matching transactions</strong><p>Adjust the filters or record a new transaction.</p></div>
      )}
      {!loading && !error && data && data.items.length > 0 && (
        <>
          <div className="ledger-table" role="table" aria-label="Transaction history">
            {Array.from(new Set(data.items.map((transaction) => transaction.tx_date))).map((txDate) => (
              <section className="ledger-date-group" key={txDate}>
                <h2>{new Date(`${txDate}T00:00:00`).toLocaleDateString('id-ID', { day: '2-digit', month: 'short', year: 'numeric' })}</h2>
                {data.items.filter((transaction) => transaction.tx_date === txDate).map((transaction) => {
                  const amount = transactionAmount(transaction)
                  const semantic = transactionSemantic(transaction.tx_type)
                  return (
                    <button type="button" className="ledger-row" key={transaction.id} onClick={() => openDetail(transaction)}>
                      <span className="ledger-row-main">
                        <span className={`ledger-type ledger-type-${semantic}`} aria-label={`Transaction type: ${transaction.tx_type.toLowerCase().replace('_', ' ')}`}>
                          {transaction.tx_type.replace('_', ' ')}
                        </span>
                        <strong>{transactionTitle(transaction)}</strong>
                        <span>{transaction.items.map((item) => item.category).join(' • ') || transaction.movements.map((movement) => movement.account).join(' • ')}</span>
                      </span>
                      <span className="ledger-row-meta">
                        <strong className={`ledger-amount ledger-${semantic}`}>{transaction.tx_type === 'EXPENSE' ? '-' : transaction.tx_type === 'INCOME' ? '+' : ''}{formatIdr(amount)}</strong>
                        <span>{transaction.tx_type.toLowerCase()}</span>
                      </span>
                    </button>
                  )
                })}
              </section>
            ))}
          </div>
          <footer className="ledger-pagination">
            <label>Rows
              <select value={params.get('page_size') || '10'} onChange={(event) => updateParam('page_size', event.target.value)}>
                <option value="5">5</option>
                <option value="10">10</option>
                <option value="25">25</option>
                <option value="50">50</option>
              </select>
            </label>
            <span>Showing {data.items.length} of {data.total}</span>
            <button type="button" disabled={data.page <= 1} onClick={() => updateParam('page', String(data.page - 1))}>Previous</button>
            <span>{data.page} / {data.pages}</span>
            <button type="button" disabled={data.page >= data.pages} onClick={() => updateParam('page', String(data.page + 1))}>Next</button>
          </footer>
        </>
      )}

      {selected && (
        <div className="ledger-drawer-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) closeDetail() }}>
          <aside
            ref={detailRef}
            className="ledger-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Transaction details"
            onKeyDown={(event) => {
              if (event.key === 'Escape') {
                event.preventDefault()
                closeDetail()
              }
            }}
          >
            <header className="ledger-drawer-header">
              <button type="button" className="ledger-drawer-close" aria-label="Close transaction details" onClick={closeDetail}><X size={18} aria-hidden="true" /></button>
            </header>
            <div className="ledger-drawer-summary">
              <span className={`ledger-type ledger-type-${transactionSemantic(selected.tx_type)}`}>
                {selected.tx_type.replace('_', ' ')}
              </span>
              <h2>{transactionTitle(selected)}</h2>
              <strong className={`ledger-drawer-amount ledger-${transactionSemantic(selected.tx_type)}`}>
                {selected.tx_type === 'EXPENSE' ? '-' : selected.tx_type === 'INCOME' ? '+' : ''}
                {formatIdr(transactionAmount(selected))}
              </strong>
            </div>
            {editing ? (
              <form className="ledger-edit-form" onSubmit={(event) => { event.preventDefault(); void saveEdit() }}>
                <h3>Edit transaction</h3>
                <label>Date
                  <input type="date" value={editDate} onChange={(event) => setEditDate(event.target.value)} />
                </label>
                {(selected.tx_type === 'EXPENSE' || selected.tx_type === 'INCOME' || selected.tx_type === 'TRANSFER') && (
                  <label>Amount
                    <input inputMode="numeric" value={editAmount} onChange={(event) => setEditAmount(event.target.value.replace(/[^0-9]/g, ''))} />
                  </label>
                )}
                {(selected.tx_type === 'EXPENSE' || selected.tx_type === 'INCOME') && (
                  <label>Description
                    <input value={editDescription} onChange={(event) => setEditDescription(event.target.value)} />
                  </label>
                )}
                {selected.tx_type === 'EXPENSE' && (
                  <>
                    <label>Category
                      <select value={editCategoryId} onChange={(event) => setEditCategoryId(event.target.value)}>
                        {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                      </select>
                    </label>
                    <label>Payment account
                      <select value={editAccountId} onChange={(event) => setEditAccountId(event.target.value)}>
                        {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                      </select>
                    </label>
                  </>
                )}
                {selected.tx_type === 'INCOME' && (
                  <label>Destination account
                    <select value={editDestinationId} onChange={(event) => setEditDestinationId(event.target.value)}>
                      {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                    </select>
                  </label>
                )}
                {editError && <p className="ledger-edit-error" role="alert">{editError}</p>}
                <div className="ledger-edit-actions">
                  <button type="button" onClick={cancelEdit}>Cancel</button>
                  <button type="submit" disabled={saving}>{saving ? 'Saving...' : 'Save'}</button>
                </div>
              </form>
            ) : (
            <>
            <dl className="ledger-detail-list">
              <div><dt>Date</dt><dd>{formatDate(selected.tx_date)}</dd></div>
              {selected.items.map((item) => (
                <div key={`${item.category_id}-${item.description || ''}`}>
                  <dt>Category</dt><dd>{item.category}</dd>
                  {item.subcategory && <><dt>Subcategory</dt><dd>{item.subcategory}</dd></>}
                  {item.description && <><dt>Notes</dt><dd>{item.description}</dd></>}
                  {item.classification !== 'UNCLASSIFIED' && <><dt>Classification</dt><dd>{item.classification}</dd></>}
                </div>
              ))}
            </dl>
            {selected.movements.length > 0 && (
              <section className="ledger-movement-section" aria-labelledby="ledger-movement-title">
                <h3 id="ledger-movement-title">Account movements</h3>
                {selected.movements.map((movement) => (
                  <div className="ledger-movement-row" key={movement.account_id}>
                    <div>
                      <strong>{movement.account}</strong>
                      <span>{movement.role}</span>
                    </div>
                    <strong className={movement.balance_delta >= 0 ? 'ledger-income' : 'ledger-expense'}>
                      {movement.balance_delta >= 0 ? '+' : '-'}{formatIdr(Math.abs(movement.balance_delta))}
                    </strong>
                  </div>
                ))}
              </section>
            )}
            {activities.length > 0 && (
              <section className="ledger-activity-section" aria-labelledby="ledger-activity-title">
                <h3 id="ledger-activity-title">Activity</h3>
                <ol className="ledger-activity-list">
                  {activities.map((activity) => (
                    <li key={activity.id}>
                      <span className="ledger-activity-dot" aria-hidden="true" />
                      <div>
                        <strong>{activity.title}</strong>
                        <time dateTime={activity.occurred_at}>{formatActivityTimestamp(activity.occurred_at)}</time>
                        <p>{activity.summary}</p>
                        {(activity.reason || activity.affected_account_name || activity.amount !== null) && (
                          <small>
                            {activity.reason ? `Reason: ${activity.reason}` : ''}
                            {activity.reason && (activity.affected_account_name || activity.amount !== null) ? ' · ' : ''}
                            {activity.affected_account_name ? `Account: ${activity.affected_account_name}` : ''}
                            {activity.affected_account_name && activity.amount !== null ? ' · ' : ''}
                            {activity.amount !== null ? `Amount: ${formatIdr(activity.amount)}` : ''}
                          </small>
                        )}
                        {activity.changed_fields.map((change) => (
                          <div className="ledger-activity-change" key={change.field}>
                            <span>{change.field.replace('_', ' ')}</span>
                            {change.field === 'account_movements' ? (
                              <small>
                                Before: {JSON.stringify(change.before)} → After: {JSON.stringify(change.after)}
                              </small>
                            ) : (
                              <small>{String(change.before ?? '—')} → {String(change.after ?? '—')}</small>
                            )}
                          </div>
                        ))}
                      </div>
                    </li>
                  ))}
                </ol>
              </section>
            )}
            {deleteError && <p className="ledger-delete-error" role="alert">{deleteError}</p>}
            <section className="ledger-actions-section" aria-labelledby="ledger-actions-title">
              <h3 id="ledger-actions-title">Actions</h3>
              <button
                type="button"
                className="ledger-edit-action"
                onClick={beginEdit}
                aria-label="Edit transaction"
              >
                <Pencil size={16} aria-hidden="true" />
                Edit transaction
              </button>
            </section>
            <section className="ledger-danger-zone" aria-labelledby="ledger-danger-title">
              <h3 id="ledger-danger-title">Danger zone</h3>
              <p>Deleting a transaction can affect account history.</p>
              {preview?.has_balance_correction ? (
                <div className="ledger-delete-linked">
                  <strong>Linked balance correction</strong>
                  <p>{preview.affected_account_name || `Account #${preview.affected_account_id}`} · {formatIdr(preview.correction_amount || 0)}</p>
                  <button type="button" onClick={() => deleteTransaction('CORRECTION_ONLY')}>Delete correction only</button>
                  <button type="button" className="ledger-delete-danger" onClick={() => setDeleteConfirmMode('BOTH')}>Delete both</button>
                </div>
              ) : (
                <button type="button" className="ledger-delete-danger" onClick={() => setDeleteConfirmMode('NORMAL')}>
                  <Trash2 size={16} aria-hidden="true" />
                  Delete transaction
                </button>
              )}
            </section>
            </>
            )}
          </aside>
        </div>
      )}
      <Dialog
        open={deleteConfirmMode !== null}
        title={deleteConfirmMode === 'BOTH' ? 'Delete balance correction and transaction?' : 'Delete this transaction?'}
        description="This affects account history and cannot be undone."
        onClose={() => setDeleteConfirmMode(null)}
      >
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => setDeleteConfirmMode(null)}>Cancel</button>
          <button type="button" className="ledger-delete-danger" onClick={() => {
            const mode = deleteConfirmMode
            setDeleteConfirmMode(null)
            if (mode) void deleteTransaction(mode)
          }}>Confirm delete</button>
        </div>
      </Dialog>
    </main>
  )
}
