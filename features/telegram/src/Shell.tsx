import type { ReactNode } from 'react'
import { toggleMasked } from './privacy'
import { TABS, type Tab } from './ui-shared'
import type { Theme } from './theme'
import { Icon } from './components/icons'

export type Page = 'ledger' | 'dividend'

// App shell (G2 extraction, G8 pl- rebuild): header, page switch
// and bottom tab bar. State stays in App; renders + reports taps.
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
    <main className="pl-shell">
<header className="pl-header">
  {hasDividend ? (
    <button type="button" className="pl-title-btn"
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
      <span className="pl-title-swap" aria-hidden="true">
        {page === 'dividend' ? '⇄ 💰' : '⇄ 🌱'}</span>
    </button>
  ) : <p>💰 Pocket Ledger</p>}
  <div className="pl-header-actions">
    {isProduction
      ? <span className="pl-environment pl-env-prod"><Icon name="rocket" size={14} /> PRODUCTION</span>
      : <span className="pl-environment"><Icon name="flask" size={14} /> TEST</span>}
    <button type="button" className="pl-icon-toggle"
      onClick={toggleMasked}
      aria-label={masked ? 'Show balances' : 'Hide balances'}
      aria-pressed={masked}
      title={masked ? 'Show balances' : 'Hide balances'}>
      <Icon name={masked ? 'eyeOff' : 'eye'} />
    </button>
    <button type="button" className="pl-icon-toggle"
      onClick={onToggleTheme}
      aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
      aria-pressed={theme === 'dark'}
      title={theme === 'dark' ? 'Light mode' : 'Dark mode'}>
      <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
    </button>
  </div>
</header>
{hasDividend && (
  <nav className="pl-page-switch" aria-label="Halaman">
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
<nav className="pl-tabbar" aria-label="Main">
  {TABS.slice(0, 2).map((t) => (
    <button key={t.id} className={tab === t.id ? 'on' : ''}
      aria-current={tab === t.id ? 'page' : undefined}
      onClick={() => onSelectTab(t.id)}>
      <span className="pl-tab-icon"><Icon name={t.id} /></span>
      <span>{t.label}</span>
    </button>
  ))}
  <button type="button" className="pl-tab-add"
    aria-label="Add transaction"
    onClick={onAdd}>
    <span className="pl-tab-add-plus" aria-hidden="true">＋</span>
    <span>Add</span>
  </button>
  {TABS.slice(2).map((t) => (
    <button key={t.id} className={tab === t.id ? 'on' : ''}
      aria-current={tab === t.id ? 'page' : undefined}
      onClick={() => onSelectTab(t.id)}>
      <span className="pl-tab-icon"><Icon name={t.id} /></span>
      <span>{t.label}</span>
    </button>
  ))}
</nav>
    </main>
  )
}
