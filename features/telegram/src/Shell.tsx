import type { ReactNode } from 'react'
import { toggleMasked } from './privacy'
import { TABS, type Tab } from './ui-shared'
import type { Theme } from './theme'

export type Page = 'ledger' | 'dividend'

// App shell (G2 extraction from App.tsx): header, page switch and
// bottom tab bar. State stays in App; this only renders + reports taps.
export default function Shell({ hasDividend, isProduction, page, masked, theme,
  tab, onTogglePage, onSelectPage, onToggleTheme, onSelectTab, onAdd, children }: {
  hasDividend: boolean
  isProduction: boolean
  page: Page
  masked: boolean
  theme: Theme
  tab: Tab
  onTogglePage: () => void
  onSelectPage: (page: Page) => void
  onToggleTheme: () => void
  onSelectTab: (tab: Tab) => void
  onAdd: () => void
  children: ReactNode
}) {
  return (
    <main className="tma-shell">
<header className="tma-header">
  {hasDividend ? (
    <button type="button" className="tma-title-btn"
      aria-pressed={page === 'dividend'}
      aria-label={page === 'dividend'
        ? 'Kembali ke halaman Pocket Ledger'
        : 'Buka halaman Perjalanan'}
      title={page === 'dividend'
        ? 'Tap untuk kembali ke Pocket Ledger'
        : 'Tap untuk buka Perjalanan'}
      onClick={onTogglePage}>
      <span>{page === 'dividend'
        ? '🌱 Perjalanan' : '💰 Pocket Ledger'}</span>
      <span className="tma-title-swap" aria-hidden="true">
        {page === 'dividend' ? '⇄ 💰' : '⇄ 🌱'}</span>
    </button>
  ) : <p>💰 Pocket Ledger</p>}
  <div className="tma-header-actions">
    {isProduction
      ? <span className="tma-environment tma-env-prod">🚀 PRODUCTION</span>
      : <span className="tma-environment">🧪 TEST</span>}
    <button type="button" className="tma-theme-toggle tma-mask-toggle"
      onClick={toggleMasked}
      aria-label={masked ? 'Show balances' : 'Hide balances'}
      aria-pressed={masked}
      title={masked ? 'Show balances' : 'Hide balances'}>
      <span aria-hidden="true">{masked ? '🙈' : '🐵'}</span>
    </button>
    <button type="button" className="tma-theme-toggle"
      onClick={onToggleTheme}
      aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
      aria-pressed={theme === 'dark'}
      title={theme === 'dark' ? 'Light mode' : 'Dark mode'}>
      <span aria-hidden="true">{theme === 'dark' ? '☀️' : '🌙'}</span>
    </button>
  </div>
</header>
{hasDividend && (
  <nav className="tma-page-switch" aria-label="Halaman">
    <button type="button" aria-pressed={page === 'ledger'}
      className={page === 'ledger' ? 'is-active' : ''}
      onClick={() => onSelectPage('ledger')}>💰 Ledger</button>
    <button type="button" aria-pressed={page === 'dividend'}
      className={page === 'dividend' ? 'is-active' : ''}
      onClick={() => onSelectPage('dividend')}>
      🌱 Perjalanan</button>
  </nav>
)}
      {children}
<nav className="tma-tabbar" aria-label="Main">
  {TABS.slice(0, 2).map((t) => (
    <button key={t.id} className={tab === t.id ? 'on' : ''}
      aria-current={tab === t.id ? 'page' : undefined}
      onClick={() => onSelectTab(t.id)}>
      <span className="tma-tab-icon">{t.icon}</span>
      <span>{t.label}</span>
    </button>
  ))}
  <button type="button" className="tma-tab-add"
    aria-label="Add transaction"
    onClick={onAdd}>
    <span className="tma-tab-add-plus" aria-hidden="true">＋</span>
    <span>Add</span>
  </button>
  {TABS.slice(2).map((t) => (
    <button key={t.id} className={tab === t.id ? 'on' : ''}
      aria-current={tab === t.id ? 'page' : undefined}
      onClick={() => onSelectTab(t.id)}>
      <span className="tma-tab-icon">{t.icon}</span>
      <span>{t.label}</span>
    </button>
  ))}
</nav>
    </main>
  )
}
