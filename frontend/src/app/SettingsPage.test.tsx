import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { SettingsPage } from './SettingsPage'

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async (input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/accounts')) {
        return new Response(JSON.stringify([
          { id: 1, name: 'Main Bank', kind: 'ASSET', subtype: 'BANK', is_reserved: false, opening_balance: 1000, opening_date: '2026-01-01', active: true, is_emergency_eligible: false, current_balance: 1000 },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      if (url.includes('/categories')) {
        return new Response(JSON.stringify([
          { id: 1, name: 'Lifestyle', tx_type: 'EXPENSE', active: true, parent_category_id: null, expense_classification: 'UNCLASSIFIED' },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response(JSON.stringify({ id: 99 }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
  })

  it('renders Accounts and Categories', async () => {
    render(<SettingsPage />)
    expect(await screen.findByRole('heading', { name: 'Accounts' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Categories' })).toBeInTheDocument()
    expect(await screen.findByText('Main Bank')).toBeInTheDocument()
  })
})
