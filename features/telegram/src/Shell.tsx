import type { ReactNode } from 'react'
import { toggleMasked } from './privacy'
import { TABS, type Tab } from './ui-shared'
import type { Theme, ThemeMode } from './theme'
import { Icon } from './components/icons'

export type Page = 'ledger' | 'dividend'

// App shell (G2 extraction, G8 pl- rebuild): header, page switch
// and bottom tab bar. State stays in App; renders + reports taps.
const THEME_LABEL: Record<ThemeMode, string> = {
  system: 'System', light: 'Light', dark: 'Dark',
}
const THEME_NEXT: Record<ThemeMode, ThemeMode> = {
  system: 'light', light: 'dark', dark: 'system',
}
const TAB_LABEL: Record<Tab, string> = {
  home: 'Home', budget: 'Insight',
  transactions: 'Transactions', settings: 'Wallet',
}

export default function Shell({ hasDividend, isProduction, page, masked, theme,
  themeMode, tab, onTogglePage, onSelectPage, onToggleTheme, onSelectTab, onAdd, children }: {
  hasDividend: boolean
  isProduction: boolean
  page: Page
  masked: boolean
  theme: Theme
  themeMode: ThemeMode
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
        ? 'Back to Pocket Ledger page'
        : 'Open Journey page'}
      title={page === 'dividend'
        ? 'Tap to go back to Pocket Ledger'
        : 'Tap to open Journey'}
      onClick={onTogglePage}>
      <span className="pl-title-text">{page === 'dividend'
        ? '🌱 Journey' : '💰 Pocket Ledger'}</span>
      <span className="pl-title-swap" aria-hidden="true">
        {page === 'dividend' ? '⇄ 💰' : '⇄ 🌱'}</span>
    </button>
  ) : <p>💰 Pocket Ledger</p>}
  <div className="pl-header-actions">
    {isProduction
      ? <span className="pl-environment pl-env-prod"><Icon name="rocket" size={12} /> PRODUCTION</span>
      : <span className="pl-environment"><Icon name="flask" size={12} /> TEST</span>}
    <button type="button" className="pl-icon-toggle"
      onClick={toggleMasked}
      aria-label={masked ? 'Show balances' : 'Hide balances'}
      aria-pressed={masked}
      title={masked ? 'Show balances' : 'Hide balances'}>
      <Icon name={masked ? 'eyeOff' : 'eye'} />
    </button>
    <button type="button" className="pl-icon-toggle"
      onClick={onToggleTheme}
      aria-label={`Theme: ${THEME_LABEL[themeMode]}. Tap for ${THEME_LABEL[THEME_NEXT[themeMode]]}`}
      title={`Theme: ${THEME_LABEL[themeMode]}`}>
      <Icon name={themeMode === 'system' ? 'monitor'
        : themeMode === 'dark' ? 'moon' : 'sun'} />
    </button>
  </div>
</header>
{hasDividend && (
  <nav className="pl-page-switch" aria-label="Page">
    <button type="button" aria-pressed={page === 'ledger'}
      className={page === 'ledger' ? 'is-active' : ''}
      onClick={() => onSelectPage('ledger')}>💰 Ledger</button>
    <button type="button" aria-pressed={page === 'dividend'}
      className={page === 'dividend' ? 'is-active' : ''}
      onClick={() => onSelectPage('dividend')}>
      🌱 Journey</button>
  </nav>
)}
      {children}
<nav className="pl-tabbar" aria-label="Main">
  {TABS.slice(0, 2).map((t) => (
    <button key={t.id} className={tab === t.id ? 'on' : ''}
      aria-current={tab === t.id ? 'page' : undefined}
      onClick={() => onSelectTab(t.id)}>
      <span className="pl-tab-icon"><Icon name={t.id} /></span>
      <span>{TAB_LABEL[t.id]}</span>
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
      <span>{TAB_LABEL[t.id]}</span>
    </button>
  ))}
</nav>
    </main>
  )
}
