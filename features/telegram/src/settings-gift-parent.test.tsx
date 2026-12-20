import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear() })

describe('hadiah istri inline new parent', () => {
  it('creates parent and saves gift parent in one flow', async () => {
    const bodies: string[] = []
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
          wife_gift: { parent_category_id: 45,
            parent_category_name: 'Charity', gift_category_id: null,
            gift_category_name: 'Hadiah / uang saku istri' },
          budget_period_id: 1, writes_enabled: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      bodies.push(String(init?.body ?? ''))
      return new Response(JSON.stringify({
        parent_category_id: 57, parent_category_name: 'Keluarga',
        gift_category_id: null,
        gift_category_name: 'Hadiah / uang saku istri',
        moved_existing_category: false, created_parent_category: true }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    render(<ToastProvider><Settings initData="x" accounts={[]}
      liabilities={[]} onDone={() => {}} /></ToastProvider>)

    const select = await screen.findByLabelText(/Parent category/)
    expect(select).toHaveValue('45')
    fireEvent.change(select, { target: { value: '-1' } })
    const input = await screen.findByLabelText(/New parent category name/)
    fireEvent.change(input, { target: { value: 'Keluarga' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save gift parent' }))

    expect(await screen.findByText(
      /now under Keluarga \(new parent category created\)/)).toBeInTheDocument()
    expect(bodies).toEqual([JSON.stringify({ new_parent_name: 'Keluarga' })])
  })
})
