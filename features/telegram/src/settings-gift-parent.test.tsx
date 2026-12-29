import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

describe('hadiah istri in My Categories (no own card)', () => {
  it('shows gift subcategory under Charity and changes parent there', async () => {
    const bodies: string[] = []
    let parentId = 45
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (u.includes('/form-data')) {
        return new Response(JSON.stringify({
          categories: [
            { id: 45, name: 'Charity', tx_type: 'EXPENSE',
              parent_category_id: null, active: true },
            { id: 9, name: 'Food', tx_type: 'EXPENSE',
              parent_category_id: null, active: true },
          ],
          wife_gift: { parent_category_id: parentId,
            parent_category_name: parentId === 45 ? 'Charity' : 'Food',
            gift_category_id: null,
            gift_category_name: 'Hadiah / uang saku istri' },
          budget_period_id: 1, writes_enabled: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      bodies.push(String(init?.body ?? ''))
      parentId = 9
      return new Response(JSON.stringify({
        parent_category_id: 9, parent_category_name: 'Food',
        gift_category_id: null,
        gift_category_name: 'Hadiah / uang saku istri',
        moved_existing_category: false }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    render(<ToastProvider><Settings initData="x" accounts={[]}
      liabilities={[]} onDone={() => {}} /></ToastProvider>)

    // No dedicated Hadiah Istri card / save button anymore.
    expect(screen.queryByText('Hadiah istri')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save gift parent' }))
      .not.toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /My Categories/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Expand subcategories of Charity' }))
    expect(await screen.findByText(/Hadiah \/ uang saku istri/)).toBeInTheDocument()
    const select = screen.getByLabelText(/Parent for Hadiah/)
    expect(select).toHaveValue('45')
    fireEvent.change(select, { target: { value: '9' } })

    expect(await screen.findByText(/now under Food/)).toBeInTheDocument()
    expect(bodies).toEqual([JSON.stringify({ parent_category_id: 9 })])
  })
})
