import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings'
import { ToastProvider } from './toast'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
})

describe('G7 Sheet replaces native confirm on Settings/child cards', () => {
  it('delete account: Sheet cancel makes no call, confirm deletes once', async () => {
    const calls: { url: string; method: string }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), method: init?.method ?? 'GET' })
      return new Response(JSON.stringify(
        String(url).includes('/form-data')
          ? { categories: [], budget_period_id: 1, writes_enabled: true }
          : { deleted: true, deactivated: false }),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const accounts = [{ account_id: 7, name: 'BCA', subtype: 'CHECKING',
      balance_as_of: 150000, currency: 'IDR', reserved: false,
      active: true }] as never[]
    render(<ToastProvider><Settings initData="x" accounts={accounts}
      liabilities={[]} onDone={() => {}} /></ToastProvider>)

    // BrandLogo attribution in expandable Settings About (V2.2 Phase B).
    fireEvent.click(screen.getByRole('button', { name: /About/ }))
    expect(screen.getByText(/idn-finlogos/)).toBeInTheDocument()
    expect(screen.getByText(/CC BY-NC 4\.0/)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /My Accounts/ }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Account actions for BCA' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Delete account BCA' }))
    const keep = await screen.findByRole('button', { name: 'Keep' })
    expect(keep).toHaveFocus()
    fireEvent.click(keep)
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(0)

    fireEvent.click(screen.getByRole('button',
      { name: 'Account actions for BCA' }))
    fireEvent.click(await screen.findByRole('button',
      { name: 'Delete account BCA' }))
    fireEvent.click(await screen.findByRole('button',
      { name: /^Delete$/ }))
    await waitFor(() => expect(
      calls.filter((c) => c.method === 'DELETE')).toHaveLength(1))
    expect(calls.find((c) => c.method === 'DELETE')?.url)
      .toContain('/api/miniapp/accounts/7')
    expect(await screen.findByText(/Account BCA deleted/))
      .toBeInTheDocument()
  })

})
