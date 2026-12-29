import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import RecentHistory from './RecentHistory'
import { resetMaskedForTests, setMasked } from './privacy'
import { ToastProvider } from './toast'
import type { RecentTransaction } from './api'

afterEach(() => {
  cleanup(); vi.unstubAllGlobals()
  sessionStorage.clear(); localStorage.clear()
  resetMaskedForTests()
  delete window.Telegram
})

const tx = (id: number): RecentTransaction => ({
  id, tx_type: 'EXPENSE', tx_date: '2026-12-18',
  description: `Tx ${id}`, category_id: 1,
  movements: [{ account_id: 1, account: 'BCA', balance_delta: -1000 * id }],
})
const ALL = Array.from({ length: 12 }, (_, i) => tx(12 - i))

function stubHistory(total = 12) {
  const fetchMock = vi.fn(async (url: string) => {
    const page = Number(new URLSearchParams(
      String(url).split('?')[1]).get('page'))
    const pages = Math.max(1, Math.ceil(total / 5))
    const clamped = Math.min(page, pages)
    return new Response(JSON.stringify({
      items: ALL.slice(0, total).slice((clamped - 1) * 5, clamped * 5),
      total, page: clamped, page_size: 5, pages,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('recent history hide/open + paging', () => {
  it('collapsed by default with count/latest summary; open shows 5', async () => {
    stubHistory()
    render(<RecentHistory initData="x" initialItems={ALL.slice(0, 10)}
      initialTotal={12} startOpen={false} openSignal={0}
      onEdit={() => {}} onDelete={async () => false}
      onRefresh={() => {}} />)
    const head = screen.getByRole('button',
      { name: 'Show recent transactions' })
    expect(head).toHaveAttribute('aria-expanded', 'false')
    expect(head).toHaveTextContent('12 transactions')
    expect(head).toHaveTextContent('latest 18 Dec 2026')
    expect(screen.queryByText(/Tx 12/)).not.toBeInTheDocument()

    fireEvent.click(head)
    expect(screen.getByRole('button',
      { name: 'Hide recent transactions' }))
      .toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText(/Tx 12/)).toBeInTheDocument()
    expect(screen.getByText(/Tx 8/)).toBeInTheDocument()
    expect(screen.queryByText(/Tx 7/)).not.toBeInTheDocument()
    expect(screen.getByText('Page 1 / 3')).toBeInTheDocument()
    expect(screen.getByRole('button',
      { name: /Previous page/ })).toBeDisabled()
  })

  it('next/prev page through full history, 5 per page', async () => {
    const fetchMock = stubHistory()
    render(<RecentHistory initData="x" initialItems={ALL.slice(0, 10)}
      initialTotal={12} startOpen openSignal={0}
      onEdit={() => {}} onDelete={async () => false}
      onRefresh={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: /Next page/ }))
    expect(await screen.findByText(/Tx 7/)).toBeInTheDocument()
    expect(screen.getByText('Page 2 / 3')).toBeInTheDocument()
    expect(screen.queryByText(/Tx 12/)).not.toBeInTheDocument()
    expect(String(fetchMock.mock.calls[0][0]))
      .toContain('/transactions/history?page=2&page_size=5')

    fireEvent.click(screen.getByRole('button', { name: /Next page/ }))
    expect(await screen.findByText(/Tx 2/)).toBeInTheDocument()
    expect(screen.getByText(/Tx 1/)).toBeInTheDocument()
    expect(screen.getByText('Page 3 / 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Next page/ })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: /Previous page/ }))
    expect(await screen.findByText(/Tx 7/)).toBeInTheDocument()
    expect(screen.getByText('Page 2 / 3')).toBeInTheDocument()
  })

  it('delete last row of last page clamps to previous page', async () => {
    let total = 11
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const page = Number(new URLSearchParams(
        String(url).split('?')[1]).get('page'))
      const pages = Math.max(1, Math.ceil(total / 5))
      const clamped = Math.min(page, pages)
      return new Response(JSON.stringify({
        items: ALL.slice(0, total).slice((clamped - 1) * 5, clamped * 5),
        total, page: clamped, page_size: 5, pages,
      }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const onRefresh = vi.fn()
    render(<RecentHistory initData="x" initialItems={ALL.slice(0, 10)}
      initialTotal={11} startOpen openSignal={0}
      onEdit={() => {}}
      onDelete={async () => { total = 10; return true }}
      onRefresh={onRefresh} />)
    fireEvent.click(screen.getByRole('button', { name: /Next page/ }))
    expect(await screen.findByText('Page 2 / 3')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Next page/ }))
    expect(await screen.findByText(/Tx 2/)).toBeInTheDocument()
    expect(screen.getByText('Page 3 / 3')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button',
      { name: 'Delete transaction Tx 2' }))
    expect(await screen.findByText('Page 2 / 2')).toBeInTheDocument()
    expect(screen.getByText(/Tx 7/)).toBeInTheDocument()
    expect(onRefresh).toHaveBeenCalled()
  })

  it('edit tap preserved and amounts respect mask', async () => {
    stubHistory()
    const onEdit = vi.fn()
    setMasked(true)
    render(<RecentHistory initData="x" initialItems={ALL.slice(0, 10)}
      initialTotal={12} startOpen openSignal={0}
      onEdit={onEdit} onDelete={async () => false}
      onRefresh={() => {}} />)
    expect(screen.getAllByText('Rp••••••')).toHaveLength(5)
    expect(screen.queryByText(/12\.000/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Edit transaction Tx 12' }))
    expect(onEdit).toHaveBeenCalledWith(
      expect.objectContaining({ id: 12 }), -12000)
  })

  it('empty state, no pager', () => {
    render(<RecentHistory initData="x" initialItems={[]}
      initialTotal={0} startOpen={false} openSignal={0}
      onEdit={() => {}} onDelete={async () => false}
      onRefresh={() => {}} />)
    expect(screen.getByText(/No transactions yet/)).toBeInTheDocument()
    expect(screen.queryByText(/Page/)).not.toBeInTheDocument()
  })

  it('Add opens bottom sheet; Transactions tab lists history', async () => {
    window.Telegram = { WebApp: {
      colorScheme: 'light', themeParams: {}, initData: 'signed-test',
      ready: () => {}, expand: () => {},
    } }
    const summary = {
      environment: 'test', user: { first_name: 'Alex' },
      position: {
        available_balance: 100000, tracked_assets: 100000,
        tracked_liabilities: 0, tracked_net_worth: 100000,
        asset_accounts: [{ account_id: 1, name: 'BCA', subtype: 'SAVINGS',
          balance_as_of: 100000, currency: 'IDR' }],
        liability_accounts: [],
      },
      budget: null, budgets: [], budget_periods: [], goals: [],
      monthly: [], recent: ALL.slice(0, 10), recent_total: 12,
    }
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      String(url).includes('/form-data')
        ? new Response(JSON.stringify({ environment: 'test',
            categories: [], budget_period_id: null, budget_periods: [],
            writes_enabled: true }),
          { status: 200, headers: { 'Content-Type': 'application/json' } })
        : String(url).includes('/transactions/history')
          ? new Response(JSON.stringify({
              items: ALL.slice(0, 10), total: 12, page: 1,
              page_size: 20, pages: 1, daily_subtotals: [] }),
            { status: 200, headers: { 'Content-Type': 'application/json' } })
          : new Response(JSON.stringify(summary),
            { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(<ToastProvider><App /></ToastProvider>)
    await screen.findByText(/Available/)

    fireEvent.click(screen.getByRole('button', { name: 'Add transaction' }))
    expect(await screen.findByRole('dialog',
      { name: 'Add transaction' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button',
      { name: 'Close add transaction' }))

    fireEvent.click(screen.getByRole('button', { name: /Transactions/ }))
    expect(await screen.findByText(/Tx 12/)).toBeInTheDocument()
    expect(screen.getByLabelText('Search transactions'))
      .toBeInTheDocument()
  })

  it('groups rows under one date heading with type word, not color only', () => {
    stubHistory()
    render(<RecentHistory initData="x" initialItems={ALL.slice(0, 5)}
      initialTotal={5} startOpen openSignal={0}
      onEdit={() => {}} onDelete={async () => false}
      onRefresh={() => {}} />)
    expect(screen.getAllByRole('heading',
      { name: '18 Dec 2026' })).toHaveLength(1)
    expect(screen.getAllByText('Expense')).toHaveLength(5)
    expect(screen.getAllByText(/Tap a transaction to edit/)).toHaveLength(1)
  })
})
