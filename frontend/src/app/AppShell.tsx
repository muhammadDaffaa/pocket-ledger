import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { ChevronLeft, ChevronRight, LayoutDashboard, Plus, List, WalletCards, Settings, Menu, X } from 'lucide-react'
import { getJson } from '../api/client'
import type { ApiHealth } from '../types/api'

type NavItem = {
  label: string
  href: string
  icon: string
}

const navItems: NavItem[] = [
  { label: 'Dashboard', href: '/dashboard', icon: 'dashboard' },
  { label: 'Add transaction', href: '/add-transaction', icon: 'plus' },
  { label: 'History', href: '/history', icon: 'history' },
  { label: 'Budgeting', href: '/budgeting', icon: 'budgeting' },
  { label: 'Settings', href: '/settings', icon: 'settings' },
]

function NavIcon({ name }: { name: string }) {
  if (name === 'dashboard') return <LayoutDashboard size={18} aria-hidden="true" />
  if (name === 'plus') return <Plus size={18} aria-hidden="true" />
  if (name === 'history') return <List size={18} aria-hidden="true" />
  if (name === 'budgeting') return <WalletCards size={18} aria-hidden="true" />
  return <Settings size={18} aria-hidden="true" />
}

export function AppShell() {
  const [collapsed, setCollapsed] = useState(() => {
    return window.localStorage.getItem('pocket-ledger-sidebar') === 'collapsed'
  })
  const [mobileOpen, setMobileOpen] = useState(false)
  const [health, setHealth] = useState<ApiHealth | null>(null)
  const [healthError, setHealthError] = useState('')
  const toggleRef = useRef<HTMLButtonElement>(null)
  const mobileMenuRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    getJson<ApiHealth>('/api/v1/health')
      .then(setHealth)
      .catch((error: unknown) =>
        setHealthError(error instanceof Error ? error.message : 'API unavailable'),
      )
  }, [])

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && mobileOpen) {
        setMobileOpen(false)
        mobileMenuRef.current?.focus()
      }
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [mobileOpen])

  const toggleCollapsed = () => {
    const next = !collapsed
    setCollapsed(next)
    window.localStorage.setItem(
      'pocket-ledger-sidebar',
      next ? 'collapsed' : 'expanded',
    )
  }

  const closeMobile = () => {
    setMobileOpen(false)
    mobileMenuRef.current?.focus()
  }

  const sidebar = (
    <aside
      className={`app-sidebar ${collapsed ? 'app-sidebar-collapsed' : ''}`}
      aria-label="Primary navigation"
    >
      <div className="app-brand">
        <span className="app-brand-mark" aria-hidden="true">PL</span>
        {!collapsed && (
          <span>
            <strong>Pocket Ledger</strong>
            <small>PERSONAL FINANCE</small>
          </span>
        )}
        <button
          ref={toggleRef}
          type="button"
          className="app-toggle"
          aria-expanded={!collapsed}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          onClick={toggleCollapsed}
        >
          {collapsed ? <ChevronRight size={18} aria-hidden="true" /> : <ChevronLeft size={18} aria-hidden="true" />}
        </button>
      </div>
      <nav className="app-nav" aria-label="Main navigation">
        {navItems.map((item) => (
          <NavLink
            key={item.href}
            className={({ isActive }) => `app-nav-link ${isActive ? 'app-nav-active' : ''}`}
            to={item.href}
            title={collapsed ? item.label : undefined}
          >
            <span className="app-nav-icon"><NavIcon name={item.icon} /></span>
            {!collapsed && <span>{item.label}</span>}
          </NavLink>
        ))}
      </nav>
    </aside>
  )

  return (
    <>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <div className={`app-root ${collapsed ? 'app-root-collapsed' : ''}`}>
      <button
        ref={mobileMenuRef}
        type="button"
        className="app-mobile-menu"
        aria-label="Open navigation"
        aria-expanded={mobileOpen}
        onClick={() => setMobileOpen(true)}
      >
        {mobileOpen ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
      </button>
      {mobileOpen && (
        <button
          type="button"
          className="app-mobile-backdrop"
          aria-label="Close navigation"
          onClick={closeMobile}
        />
      )}
      <div className={`app-desktop-sidebar ${mobileOpen ? 'app-mobile-open' : ''}`}>
        {sidebar}
      </div>
      <div id="main-content" tabIndex={-1}>
        <span className={`app-health app-health-shell ${healthError ? 'app-health-error' : ''}`}>
          {healthError ? 'API unavailable' : health ? `API ${health.status}` : 'Checking API'}
        </span>
        <Outlet />
      </div>
    </div>
    </>
  )
}
