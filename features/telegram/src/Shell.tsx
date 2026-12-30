import type { ReactNode } from 'react'
import { toggleMasked } from './privacy'
import { TABS, type Tab } from './ui-shared'
import type { Theme, ThemeMode } from './theme'
import { Icon } from './components/icons'

// Quiet Wealth shell (30 Dec 2026): leaf mark + Pocket Ledger,
// gear (accounts/settings full list), eye, theme; bottom nav
// Home | Transactions | + Add (pine circle) | Budget | Perjalanan.
const THEME_LABEL: Record<ThemeMode, string> = {
  system: 'System', light: 'Light', dark: 'Dark',
}
const THEME_NEXT: Record<ThemeMode, ThemeMode> = {
  system: 'light', light: 'dark', dark: 'system',
}
const TAB_LABEL: Record<Tab, string> = {
  home: 'Home', transactions: 'Transactions',
  budget: 'Budget', perjalanan: 'Perjalanan',
}

export default function Shell({ isProduction, masked, theme,
  themeMode, tab, settingsOpen, onOpenSettings, onToggleTheme,
  onSelectTab, onAdd, children }: {
  isProduction: boolean
  masked: boolean
  theme: Theme
  themeMode: ThemeMode
  tab: Tab
  settingsOpen: boolean
  onOpenSettings: () => void
  onToggleTheme: () => void
  onSelectTab: (tab: Tab) => void
  onAdd: () => void
  children: ReactNode
}) {
  const tabBtn = (t: (typeof TABS)[number]) => (
    <button key={t.id} type="button"
      className={!settingsOpen && tab === t.id ? 'on' : ''}
      aria-current={!settingsOpen && tab === t.id ? 'page' : undefined}
      onClick={() => onSelectTab(t.id)}>
      <span className="pl-tab-icon"><Icon name={t.id} /></span>
      <span>{TAB_LABEL[t.id]}</span>
    </button>
  )
  return (
    <main className="pl-shell">
      <header className={`pl-header${tab === 'home' && !settingsOpen ? ' pl-header-home' : ''}`}>
        <p>
          <span className="pl-leaf" aria-hidden="true">
            <Icon name="sprout" size={18} />
          </span>
          Pocket Ledger
        </p>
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
          <button type="button" className="pl-icon-toggle"
            onClick={onOpenSettings}
            aria-label="Accounts and settings"
            aria-pressed={settingsOpen}
            title="Accounts and settings">
            <Icon name="gear" />
          </button>
        </div>
      </header>
      {children}
      <nav className="pl-tabbar" aria-label="Main">
        {TABS.slice(0, 2).map(tabBtn)}
        <button type="button" className="pl-tab-add"
          aria-label="Add transaction"
          onClick={onAdd}>
          <span className="pl-tab-add-plus" aria-hidden="true">
            <Icon name="plus" size={24} />
          </span>
          <span>Add</span>
        </button>
        {TABS.slice(2).map(tabBtn)}
      </nav>
    </main>
  )
}
