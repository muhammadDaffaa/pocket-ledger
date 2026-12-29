import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

describe('settings collapse', () => {
  it('sections default closed with count summary, expand reveals rows', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({
      categories: [
        { id: 1, name: 'Lifestyle', tx_type: 'EXPENSE', parent_category_id: null, active: true },
        { id: 2, name: 'Hobby', tx_type: 'EXPENSE', parent_category_id: 1, active: true },
        { id: 3, name: 'Food', tx_type: 'EXPENSE', parent_category_id: null, active: true },
      ],
      budget_period_id: 1, writes_enabled: true,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider><Settings initData="x"
      accounts={[{ account_id: 1, name: 'BCA', subtype: 'CHECKING', balance_as_of: 1000, active: true }]}
      liabilities={[]} onDone={() => {}} /></ToastProvider>)
    // closed by default: summary visible, rows hidden
    expect(await screen.findByText(/2 parent · 1 sub/)).toBeInTheDocument()
    expect(screen.queryByText(/BCA/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Hobby/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByText(/Accounts/))
    expect(await screen.findByText(/BCA/)).toBeInTheDocument()
    fireEvent.click(screen.getByText(/My Categories/))
    // UI v2 Fase 5: subcategories collapse under their parent.
    expect(screen.queryByText(/Hobby/)).not.toBeInTheDocument()
    fireEvent.click(await screen.findByRole('button',
      { name: 'Expand subcategories of Lifestyle' }))
    expect(await screen.findByText(/Hobby/)).toBeInTheDocument()
    // state remembered in session
    expect(sessionStorage.getItem('pl-ui-settings')).toContain('"accounts":true')
  })
})
