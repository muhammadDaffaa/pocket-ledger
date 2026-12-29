import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

type Cat = { id: number; name: string; tx_type: string;
  parent_category_id: number | null; active: boolean;
  suggested_accounts: { id: number; name: string; kind: string }[] }

function setup(failSave = false) {
  const cats: Cat[] = [
    { id: 34, name: 'Financial Allocation', tx_type: 'ALLOCATION',
      parent_category_id: null, active: true,
      suggested_accounts: [{ id: 3, name: 'Calm Fund', kind: 'ASSET' }] },
    { id: 35, name: 'Saving', tx_type: 'ALLOCATION',
      parent_category_id: 34, active: true, suggested_accounts: [] },
    { id: 9, name: 'Food', tx_type: 'EXPENSE',
      parent_category_id: null, active: true, suggested_accounts: [] },
  ]
  const calls: string[] = []
  const accName = (id: number) =>
    ({ 1: 'BCA', 3: 'Calm Fund', 4: "Anak's Saving" } as Record<number, string>)[id]
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url)
    if (u.includes('/form-data')) {
      return new Response(JSON.stringify({
        categories: cats, budget_period_id: 1, writes_enabled: true }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    calls.push(`${init?.method ?? 'GET'} ${u} ${init?.body ?? ''}`)
    if (failSave) {
      return new Response(JSON.stringify({ detail: 'boom' }),
        { status: 500, headers: { 'Content-Type': 'application/json' } })
    }
    const link = u.match(/categories\/(\d+)\/account-links(?:\/(\d+))?/)
    if (link) {
      const cat = cats.find((c) => c.id === Number(link[1]))!
      if (init?.method === 'DELETE') {
        cat.suggested_accounts = cat.suggested_accounts
          .filter((a) => a.id !== Number(link[2]))
      } else {
        const aid = JSON.parse(String(init?.body)).account_id as number
        if (!cat.suggested_accounts.some((a) => a.id === aid)) {
          cat.suggested_accounts.push({ id: aid, name: accName(aid), kind: 'ASSET' })
        }
      }
    }
    return new Response(JSON.stringify({ id: 1, unlinked: true }),
      { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
  render(<ToastProvider><Settings initData="x"
    accounts={[
      { account_id: 1, name: 'BCA', subtype: 'CHECKING', balance_as_of: 0, active: true },
      { account_id: 3, name: 'Calm Fund', subtype: 'SAVINGS', balance_as_of: 0, active: true },
      { account_id: 4, name: "Anak's Saving", subtype: 'SAVINGS', balance_as_of: 0, active: true },
    ]}
    liabilities={[]} onDone={() => {}} /></ToastProvider>)
  return calls
}

describe('settings suggestion simplification', () => {
  it('clean list, tap row opens sheet, save updates line + toast, clear works', async () => {
    const calls = setup()
    fireEvent.click(await screen.findByText(/My Categories/))
    // Clean list: only the muted 💡 line, no controls in the list.
    expect(await screen.findByText('Suggested: Calm Fund')).toBeInTheDocument()
    expect(screen.queryByText(/Set suggestion/)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Default suggestion account/)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Remove default suggestion/)).not.toBeInTheDocument()
    // Saving has no suggestion -> no 💡 line for it (only one 💡 line total).
    expect(document.querySelectorAll(".pl-suggestion-line")).toHaveLength(1)

    // Tap the allocation row -> sheet with multi-select.
    fireEvent.click(screen.getByRole('button',
      { name: 'Category actions for Financial Allocation' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Edit suggestion for Financial Allocation' }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    expect(screen.getByLabelText(/Calm Fund/)).toBeChecked()
    expect(screen.getByLabelText(/BCA/)).not.toBeChecked()
    fireEvent.click(screen.getByLabelText(/Anak's Saving/))
    fireEvent.click(screen.getByRole('button', { name: 'Save suggestion' }))

    expect(await screen.findByTestId('toast-success'))
      .toHaveTextContent("Suggestion saved for Financial Allocation: Calm Fund, Anak's Saving")
    expect(await screen.findByText("Suggested: Calm Fund, Anak's Saving"))
      .toBeInTheDocument()
    expect(calls.some((c) => c.includes('POST /api/miniapp/categories/34/account-links')
      && c.includes('"account_id":4'))).toBe(true)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    // Clear all -> line disappears, toast confirms.
    fireEvent.click(screen.getByRole('button',
      { name: 'Category actions for Financial Allocation' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Edit suggestion for Financial Allocation' }))
    fireEvent.click(await screen.findByLabelText(/Calm Fund/))
    fireEvent.click(screen.getByLabelText(/Anak's Saving/))
    fireEvent.click(screen.getByRole('button', { name: 'Save suggestion' }))
    expect(await screen.findByText(/Suggestion cleared for Financial Allocation/))
      .toBeInTheDocument()
    await vi.waitFor(() =>
      expect(document.querySelectorAll(".pl-suggestion-line")).toHaveLength(0))
    expect(calls.filter((c) => c.startsWith('DELETE'))).toHaveLength(2)
  })

  it('failed save shows error toast and keeps sheet open', async () => {
    setup(true)
    fireEvent.click(await screen.findByText(/My Categories/))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Expand subcategories of Financial Allocation' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Category actions for Saving' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Edit suggestion for Saving' }))
    fireEvent.click(await screen.findByLabelText(/BCA/))
    fireEvent.click(screen.getByRole('button', { name: 'Save suggestion' }))
    expect(await screen.findByTestId('toast-error'))
      .toHaveTextContent('Failed to save suggestion for Saving')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})
