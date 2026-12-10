import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { getJson } from '../api/client'
import type { AccountResponse, CategoryResponse } from '../types/api'
import { Dialog } from '../components/ui/Dialog'
import { AccountRow } from '../components/settings/AccountRow'
import { CategoryRow } from '../components/settings/CategoryRow'

export function SettingsPage() {
  const [accounts, setAccounts] = useState<AccountResponse[]>([])
  const [categories, setCategories] = useState<CategoryResponse[]>([])
  const [error, setError] = useState('')
  const [accountName, setAccountName] = useState('')
  const [accountKind, setAccountKind] = useState('ASSET')
  const [accountSubtype, setAccountSubtype] = useState('CASH')
  const [openingBalance, setOpeningBalance] = useState('0')
  const [categoryName, setCategoryName] = useState('')
  const [categoryType, setCategoryType] = useState('EXPENSE')
  const [parentCategoryId, setParentCategoryId] = useState('')
  const [accountDeleteTarget, setAccountDeleteTarget] = useState<AccountResponse | null>(null)
  const [categoryDeleteTarget, setCategoryDeleteTarget] = useState<CategoryResponse | null>(null)

  const load = async () => {
    setError('')
    try {
      const [accountRows, categoryRows] = await Promise.all([
        getJson<AccountResponse[]>('/api/v1/accounts'),
        getJson<CategoryResponse[]>('/api/v1/categories'),
      ])
      setAccounts(accountRows)
      setCategories(categoryRows)
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Settings unavailable')
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const createAccount = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    const amount = Number(openingBalance)
    if (!accountName.trim() || !Number.isInteger(amount) || amount < 0) {
      setError('Account name and a non-negative opening balance are required.')
      return
    }
    try {
      const response = await fetch('/api/v1/accounts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: accountName.trim(),
          kind: accountKind,
          subtype: accountSubtype,
          opening_balance: amount,
          opening_date: new Date().toISOString().slice(0, 10),
        }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.message || payload.detail || 'Account could not be created')
      setAccountName('')
      setOpeningBalance('0')
      await load()
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Account could not be created')
    }
  }

  const toggleAccount = async (account: AccountResponse, active: boolean) => {
    setError('')
    try {
      const response = await fetch(`/api/v1/accounts/${account.id}/active`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active }),
      })
      if (!response.ok) throw new Error('Account state could not be updated')
      await load()
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Account state could not be updated')
    }
  }

  const deleteAccount = async (account: AccountResponse) => {
    setError('')
    try {
      const response = await fetch(`/api/v1/accounts/${account.id}`, { method: 'DELETE' })
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}))
        throw new Error(payload.detail || payload.message || 'Account is referenced and cannot be deleted')
      }
      await load()
      setAccountDeleteTarget(null)
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Account could not be deleted')
    }
  }

  const createCategory = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    if (!categoryName.trim()) {
      setError('Category name is required.')
      return
    }
    try {
      const response = await fetch('/api/v1/categories', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: categoryName.trim(),
          tx_type: categoryType,
          parent_category_id: parentCategoryId ? Number(parentCategoryId) : null,
        }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.detail || payload.message || 'Category could not be created')
      setCategoryName('')
      setParentCategoryId('')
      await load()
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Category could not be created')
    }
  }

  const toggleCategory = async (category: CategoryResponse, active: boolean) => {
    setError('')
    try {
      const response = await fetch(`/api/v1/categories/${category.id}/active`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active }),
      })
      if (!response.ok) throw new Error('Category state could not be updated')
      await load()
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Category state could not be updated')
    }
  }

  const setClassification = async (category: CategoryResponse, classification: string) => {
    if (category.tx_type !== 'EXPENSE') return
    setError('')
    try {
      const response = await fetch(`/api/v1/categories/${category.id}/expense-classification`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ classification }),
      })
      if (!response.ok) throw new Error('Classification could not be updated')
      await load()
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Classification could not be updated')
    }
  }

  const deleteCategory = async (category: CategoryResponse) => {
    setError('')
    try {
      const response = await fetch(`/api/v1/categories/${category.id}`, { method: 'DELETE' })
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}))
        throw new Error(payload.detail || payload.message || 'Category is referenced and cannot be deleted')
      }
      await load()
      setCategoryDeleteTarget(null)
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Category could not be deleted')
    }
  }

  return (
    <main className="config-shell">
      <header className="config-header">
        <p className="app-eyebrow">ACCOUNTS AND REFERENCE DATA</p>
        <h1>Settings</h1>
      </header>

      {error && <p className="config-error" role="alert">{error}</p>}

      <section className="config-section" aria-labelledby="config-accounts-title">
        <header>
          <div><h2 id="config-accounts-title">Accounts</h2><p>Configure balances and account availability.</p></div>
        </header>
        <form className="config-create-form" onSubmit={createAccount}>
          <label>Name<input value={accountName} onChange={(event) => setAccountName(event.target.value)} /></label>
          <label>Kind
            <select value={accountKind} onChange={(event) => setAccountKind(event.target.value)}>
              <option value="ASSET">Asset</option>
              <option value="LIABILITY">Liability</option>
            </select>
          </label>
          <label>Subtype
            <select value={accountSubtype} onChange={(event) => setAccountSubtype(event.target.value)}>
              <option value="CASH">Cash</option>
              <option value="BANK">Bank</option>
              <option value="EWALLET">E-Wallet</option>
              <option value="SAVINGS_FUND">Savings Fund</option>
              <option value="CREDIT_CARD">Credit Card</option>
              <option value="PERSONAL_DEBT">Personal Debt</option>
            </select>
          </label>
          <label>Opening balance<input inputMode="numeric" value={openingBalance} onChange={(event) => setOpeningBalance(event.target.value.replace(/[^0-9]/g, ''))} /></label>
          <button type="submit">Add account</button>
        </form>
        <div className="config-list">
          {accounts.map((account) => (
            <AccountRow
              key={account.id}
              account={account}
              onToggle={(active) => toggleAccount(account, active)}
              onDelete={() => setAccountDeleteTarget(account)}
            />
          ))}
        </div>
      </section>

      <section className="config-section" aria-labelledby="config-categories-title">
        <header>
          <div><h2 id="config-categories-title">Categories</h2><p>Manage categories and subcategories.</p></div>
        </header>
        <form className="config-create-form" onSubmit={createCategory}>
          <label>Name<input value={categoryName} onChange={(event) => setCategoryName(event.target.value)} /></label>
          <label>Type
            <select value={categoryType} onChange={(event) => setCategoryType(event.target.value)}>
              <option value="EXPENSE">Expense</option>
              <option value="INCOME">Income</option>
            </select>
          </label>
          <label>Parent category
            <select value={parentCategoryId} onChange={(event) => setParentCategoryId(event.target.value)}>
              <option value="">None · Root category</option>
              {categories.filter((category) => category.parent_category_id === null).map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select>
          </label>
          <button type="submit">Add category</button>
        </form>
        <div className="config-list">
          {categories.map((category) => (
            <CategoryRow
              key={category.id}
              category={category}
              onToggle={(active) => toggleCategory(category, active)}
              onClassification={(classification) => setClassification(category, classification)}
              onDelete={() => setCategoryDeleteTarget(category)}
            />
          ))}
        </div>
      </section>
      <Dialog
        open={accountDeleteTarget !== null}
        title="Delete account?"
        description={accountDeleteTarget ? `Delete ${accountDeleteTarget.name}? Referenced accounts cannot be deleted.` : undefined}
        onClose={() => setAccountDeleteTarget(null)}
      >
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => setAccountDeleteTarget(null)}>Cancel</button>
          <button type="button" className="ledger-delete-danger" onClick={() => accountDeleteTarget && deleteAccount(accountDeleteTarget)}>Delete</button>
        </div>
      </Dialog>
      <Dialog
        open={categoryDeleteTarget !== null}
        title="Delete category?"
        description={categoryDeleteTarget ? `Delete ${categoryDeleteTarget.name}? Referenced categories require deactivation.` : undefined}
        onClose={() => setCategoryDeleteTarget(null)}
      >
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => setCategoryDeleteTarget(null)}>Cancel</button>
          <button type="button" className="ledger-delete-danger" onClick={() => categoryDeleteTarget && deleteCategory(categoryDeleteTarget)}>Delete</button>
        </div>
      </Dialog>
    </main>
  )
}
