import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { vi, describe, it, expect } from 'vitest'
import { AppRoutes } from './App'

vi.mock('./app/AppShell', async () => {
  const { Outlet, NavLink } = await import('react-router-dom')
  return {
    AppShell: () => (
      <div>
        <nav aria-label="Main navigation">
          <NavLink to="/dashboard">Dashboard</NavLink>
          <NavLink to="/add-transaction">Add transaction</NavLink>
          <NavLink to="/history">History</NavLink>
          <NavLink to="/budgeting">Budgeting</NavLink>
          <NavLink to="/settings">Settings</NavLink>
        </nav>
        <Outlet />
      </div>
    ),
  }
})

vi.mock('./app/DashboardPage', () => ({ DashboardPage: () => <h1>Dashboard</h1> }))
vi.mock('./app/AddTransactionPage', () => ({ AddTransactionPage: () => <h1>Add transaction</h1> }))
vi.mock('./app/HistoryPage', () => ({ HistoryPage: () => <h1>Transaction history</h1> }))
vi.mock('./app/BudgetingPage', () => ({ BudgetingPage: () => <h1>Budgeting</h1> }))
vi.mock('./app/SettingsPage', () => ({ SettingsPage: () => <h1>Settings</h1> }))

function LocationProbe() {
  const location = useLocation()
  return <output aria-label="Current location">{`${location.pathname}${location.search}`}</output>
}

function renderRoute(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
      <LocationProbe />
    </MemoryRouter>,
  )
}

describe('App routing', () => {
  it('redirects index to dashboard', async () => {
    renderRoute('/')
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeInTheDocument())
    expect(screen.getByLabelText('Current location')).toHaveTextContent('/dashboard')
  })

  it('renders a Not Found state with a working dashboard return', async () => {
    renderRoute('/unknown-g07')
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: 'Return to Dashboard' }))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeInTheDocument())
  })

  it.each([
    ['/dashboard', 'Dashboard'],
    ['/add-transaction', 'Add transaction'],
    ['/history', 'Transaction history'],
    ['/budgeting', 'Budgeting'],
    ['/settings', 'Settings'],
  ])('renders existing route %s', (path, heading) => {
    renderRoute(path)
    expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument()
  })

  it('preserves History query parameters', () => {
    renderRoute('/history?type=expense&page=2')
    expect(screen.getByLabelText('Current location')).toHaveTextContent('/history?type=expense&page=2')
  })
})
