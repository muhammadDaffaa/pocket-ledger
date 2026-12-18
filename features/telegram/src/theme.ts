import { getTelegramWebApp } from './telegram'

export type Theme = 'light' | 'dark'

export const THEME_STORAGE_KEY = 'pl-theme'

export function getStoredTheme(): Theme | null {
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY)
    return raw === 'light' || raw === 'dark' ? raw : null
  } catch { return null }
}

export function resolveInitialTheme(): Theme {
  const stored = getStoredTheme()
  if (stored) return stored
  const scheme = getTelegramWebApp()?.colorScheme
  if (scheme === 'light' || scheme === 'dark') return scheme
  try {
    if (typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      return 'dark'
    }
  } catch { /* fall through to light */ }
  return 'light'
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

export function persistTheme(theme: Theme) {
  try { localStorage.setItem(THEME_STORAGE_KEY, theme) } catch { /* private mode */ }
}

export function initTheme(): Theme {
  const theme = resolveInitialTheme()
  applyTheme(theme)
  return theme
}
