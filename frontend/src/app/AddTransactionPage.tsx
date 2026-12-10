import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { getJson } from '../api/client'
import type {
  AccountResponse,
  BudgetCurrentResponse,
  CategoryResponse,
} from '../types/api'
import { AmountInput } from '../components/add/AmountInput'
import { TypeSelector } from '../components/add/TypeSelector'
import type { AddMode } from '../components/add/TypeSelector'

type ExpenseItem = {
  id: number
  categoryId: string
  amount: string
  description: string
}

type ExpensePayment = {
  id: number
  accountId: string
  amount: string
}

function formatIdr(amount: number): string {
  return new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0,
  }).format(amount)
}

export function AddTransactionPage() {
  const [mode, setMode] = useState<AddMode>('EXPENSE')
  const [accounts, setAccounts] = useState<AccountResponse[]>([])
  const [categories, setCategories] = useState<CategoryResponse[]>([])
  const [periodId, setPeriodId] = useState<number | null>(null)
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [amount, setAmount] = useState('')
  const [description, setDescription] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [sourceAccountId, setSourceAccountId] = useState('')
  const [destinationAccountId, setDestinationAccountId] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState<{ id: number } | null>(null)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [expenseItems, setExpenseItems] = useState<ExpenseItem[]>([
    { id: 1, categoryId: '', amount: '', description: '' },
  ])
  const [expensePayments, setExpensePayments] = useState<ExpensePayment[]>([
    { id: 1, accountId: '', amount: '' },
  ])
  const [nextRowId, setNextRowId] = useState(2)

  useEffect(() => {
    Promise.all([
      getJson<AccountResponse[]>('/api/v1/accounts'),
      getJson<CategoryResponse[]>('/api/v1/categories'),
      getJson<BudgetCurrentResponse>('/api/v1/budgets/current'),
    ]).then(([accountRows, categoryRows, budget]) => {
      setAccounts(accountRows)
      setCategories(categoryRows)
      setPeriodId(budget.period?.id ?? null)
      const firstAsset = accountRows.find((account) => account.kind === 'ASSET')
      if (firstAsset) {
        setAccountId(String(firstAsset.id))
        setDestinationAccountId(String(firstAsset.id))
      }
    }).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : 'Unable to load transaction controls'))
  }, [])

  const resetSuccess = () => {
    setSuccess(null)
    setAmount('')
    setDescription('')
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setSuccess(null)
    const numericAmount = Number(amount)
    if (!Number.isInteger(numericAmount) || numericAmount <= 0 || !date) {
      setError('Date and a positive whole-Rupiah amount are required.')
      return
    }

    let path = ''
    let payload: object = {}
    if (mode === 'EXPENSE') {
      if (!periodId || !categoryId || !accountId) {
        setError('Budget cycle, category, and account are required.')
        return
      }
      path = '/api/v1/transactions/expenses'
      payload = {
        tx_date: date,
        budget_period_id: periodId,
        items: [{ category_id: Number(categoryId), amount: numericAmount, description: description || null }],
        payments: [{ account_id: Number(accountId), amount: numericAmount }],
        description: description || null,
      }
      if (advancedOpen) {
        const items = expenseItems.map((item) => ({
          category_id: Number(item.categoryId),
          amount: Number(item.amount),
          description: item.description || null,
        }))
        if (items.length === 0 || items.some((item) => !item.category_id || !Number.isInteger(item.amount) || item.amount <= 0)) {
          setError('Each expense item requires a category and positive whole-Rupiah amount.')
          return
        }
        const payments = expensePayments.map((payment) => ({
          account_id: Number(payment.accountId),
          amount: Number(payment.amount),
        }))
        if (payments.length === 0 || payments.some((payment) => !payment.account_id || !Number.isInteger(payment.amount) || payment.amount <= 0)) {
          setError('Each payment requires an account and positive whole-Rupiah amount.')
          return
        }
        const transactionTotal = items.reduce((sum, item) => sum + item.amount, 0)
        const paymentTotal = payments.reduce((sum, payment) => sum + payment.amount, 0)
        if (paymentTotal !== transactionTotal) {
          setError('Split payment total must equal the transaction total.')
          return
        }
        path = '/api/v1/transactions/batch'
        payload = {
          operations: [{
            operation_type: 'EXPENSE',
            tx_date: date,
            budget_period_id: periodId,
            items,
            payments,
            description: description || null,
          }],
        }
      }
    } else if (mode === 'INCOME') {
      if (!destinationAccountId || !categoryId) {
        setError('Destination account and income category are required.')
        return
      }
      path = '/api/v1/transactions/income'
      payload = {
        tx_date: date,
        destination_account_id: Number(destinationAccountId),
        received_amount: numericAmount,
        items: [{ category_id: Number(categoryId), amount: numericAmount, description: description || null }],
        counterparty: null,
        description: description || null,
      }
    } else {
      if (!sourceAccountId || !destinationAccountId || sourceAccountId === destinationAccountId) {
        setError('Choose two different source and destination accounts.')
        return
      }
      path = '/api/v1/transactions/transfers'
      payload = {
        tx_date: date,
        source_account_id: Number(sourceAccountId),
        destination_account_id: Number(destinationAccountId),
        amount: numericAmount,
        description: description || null,
      }
    }

    setSubmitting(true)
    try {
      const response = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      })
      const result = await response.json().catch(() => ({}))
      if (!response.ok) {
        const message = result.detail?.message || result.message || result.detail || 'Transaction could not be saved.'
        setError(typeof message === 'string' ? message : 'Transaction could not be saved.')
        return
      }
      setSuccess({ id: result.id ?? result.transaction_ids?.[0] })
    } catch {
      setError('Network error. Transaction was not confirmed.')
    } finally {
      setSubmitting(false)
    }
  }

  const expenseCategories = categories.filter((category) => category.tx_type === 'EXPENSE')
  const incomeCategories = categories.filter((category) => category.tx_type === 'INCOME')

  return (
    <main className="entry-transaction-shell">
      <header className="entry-transaction-header">
        <div>
          <p className="app-eyebrow">LEDGER ENTRY</p>
          <h1>Add transaction</h1>
        </div>
        <a className="entry-secondary-link" href="/transactions">View History</a>
      </header>

      {success && (
        <section className="entry-success" role="status" aria-live="polite">
          <strong>Transaction saved</strong>
          <span>Transaction #{success.id}</span>
          <div>
            <a href="/ui-shell/history">View transaction</a>
            <button type="button" onClick={resetSuccess}>Add another</button>
          </div>
        </section>
      )}

      <form className="entry-transaction-form" onSubmit={submit}>
        <TypeSelector mode={mode} onChange={(type) => { setMode(type); setError(''); setSuccess(null) }} />
        <AmountInput value={amount} onChange={setAmount} />

        <div className="entry-form-grid">
          {mode === 'EXPENSE' && (
            <>
              <label>Category
                <select value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
                  <option value="">Choose category</option>
                  {expenseCategories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                </select>
              </label>
              <label>Account
                <select value={accountId} onChange={(event) => setAccountId(event.target.value)}>
                  <option value="">Choose account</option>
                  {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                </select>
              </label>
            </>
          )}
          {mode === 'INCOME' && (
            <>
              <label>Income category
                <select value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
                  <option value="">Choose category</option>
                  {incomeCategories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                </select>
              </label>
              <label>Destination account
                <select value={destinationAccountId} onChange={(event) => setDestinationAccountId(event.target.value)}>
                  <option value="">Choose account</option>
                  {accounts.filter((account) => account.kind === 'ASSET').map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                </select>
              </label>
            </>
          )}
          {mode === 'TRANSFER' && (
            <>
              <label>From account
                <select value={sourceAccountId} onChange={(event) => setSourceAccountId(event.target.value)}>
                  <option value="">Choose source</option>
                  {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                </select>
              </label>
              <label>To account
                <select value={destinationAccountId} onChange={(event) => setDestinationAccountId(event.target.value)}>
                  <option value="">Choose destination</option>
                  {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                </select>
              </label>
            </>
          )}
          <label>Date
            <input type="date" value={date} onChange={(event) => setDate(event.target.value)} />
          </label>
          <label>Description <span>optional</span>
            <input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Optional detail" />
          </label>
        </div>

        {mode === 'EXPENSE' && (
          <section className="entry-advanced">
            <button type="button" aria-expanded={advancedOpen} onClick={() => setAdvancedOpen((open) => !open)}>
              Advanced options
            </button>
            {advancedOpen && (
              <div className="entry-advanced-fields">
                <fieldset className="entry-row-collection">
                  <legend>Expense items</legend>
                  {expenseItems.map((item, index) => (
                    <div className="entry-row" key={item.id}>
                      <label>Item {index + 1} category
                        <select value={item.categoryId} onChange={(event) => setExpenseItems((rows) => rows.map((row) => row.id === item.id ? { ...row, categoryId: event.target.value } : row))}>
                          <option value="">Choose category</option>
                          {expenseCategories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                        </select>
                      </label>
                      <label>Item {index + 1} amount
                        <input inputMode="numeric" value={item.amount} onChange={(event) => setExpenseItems((rows) => rows.map((row) => row.id === item.id ? { ...row, amount: event.target.value.replace(/[^0-9]/g, '') } : row))} placeholder="0" />
                      </label>
                      <label>Item {index + 1} description
                        <input value={item.description} onChange={(event) => setExpenseItems((rows) => rows.map((row) => row.id === item.id ? { ...row, description: event.target.value } : row))} placeholder="Optional" />
                      </label>
                      <button type="button" aria-label={`Remove item ${index + 1}`} disabled={expenseItems.length === 1} onClick={() => setExpenseItems((rows) => rows.filter((row) => row.id !== item.id))}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => { setExpenseItems((rows) => [...rows, { id: nextRowId, categoryId: '', amount: '', description: '' }]); setNextRowId((id) => id + 1) }}>+ Add item</button>
                </fieldset>
                <fieldset className="entry-row-collection">
                  <legend>Payments</legend>
                  {expensePayments.map((payment, index) => (
                    <div className="entry-row" key={payment.id}>
                      <label>Payment {index + 1} account
                        <select value={payment.accountId} onChange={(event) => setExpensePayments((rows) => rows.map((row) => row.id === payment.id ? { ...row, accountId: event.target.value } : row))}>
                          <option value="">Choose account</option>
                          {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                        </select>
                      </label>
                      <label>Payment {index + 1} amount
                        <input inputMode="numeric" value={payment.amount} onChange={(event) => setExpensePayments((rows) => rows.map((row) => row.id === payment.id ? { ...row, amount: event.target.value.replace(/[^0-9]/g, '') } : row))} placeholder="0" />
                      </label>
                      <button type="button" aria-label={`Remove payment ${index + 1}`} disabled={expensePayments.length === 1} onClick={() => setExpensePayments((rows) => rows.filter((row) => row.id !== payment.id))}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => { setExpensePayments((rows) => [...rows, { id: nextRowId, accountId: '', amount: '' }]); setNextRowId((id) => id + 1) }}>+ Add payment account</button>
                </fieldset>
                <div className="entry-difference" aria-live="polite">
                  <span>Items total <strong>{formatIdr(expenseItems.reduce((sum, item) => sum + (Number(item.amount) || 0), 0))}</strong></span>
                  <span>Payments total <strong>{formatIdr(expensePayments.reduce((sum, payment) => sum + (Number(payment.amount) || 0), 0))}</strong></span>
                  <span>Difference <strong>{formatIdr(expensePayments.reduce((sum, payment) => sum + (Number(payment.amount) || 0), 0) - expenseItems.reduce((sum, item) => sum + (Number(item.amount) || 0), 0))}</strong></span>
                </div>
              </div>
            )}
          </section>
        )}

        {error && <p className="entry-form-error" role="alert">{error}</p>}
        <button type="submit" className={`entry-submit entry-submit-${mode.toLowerCase()}`} disabled={submitting}>
          {submitting ? 'Saving...' : `Save ${mode.toLowerCase()}`}
        </button>
      </form>
    </main>
  )
}
