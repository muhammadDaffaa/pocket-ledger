import { getTelegramWebApp } from './telegram'

export type Theme = 'light' | 'dark'
/** Pilihan user: Sistem (ikut Telegram colorScheme) | Terang | Gelap. */
export type ThemeMode = 'system' | Theme

export const THEME_STORAGE_KEY = 'pl-theme'

export function getStoredThemeMode(): ThemeMode {
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY)
    return raw === 'light' || raw === 'dark' || raw === 'system'
      ? raw : 'system'
  } catch { return 'system' }
}

export function getStoredTheme(): Theme | null {
  const mode = getStoredThemeMode()
  return mode === 'system' ? null : mode
}

export function resolveTheme(mode: ThemeMode): Theme {
  if (mode !== 'system') return mode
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

export function resolveInitialTheme(): Theme {
  return resolveTheme(getStoredThemeMode())
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

export function persistThemeMode(mode: ThemeMode) {
  try { localStorage.setItem(THEME_STORAGE_KEY, mode) } catch { /* private mode */ }
}

export function persistTheme(theme: Theme) {
  persistThemeMode(theme)
}

export function initTheme(): Theme {
  const theme = resolveInitialTheme()
  applyTheme(theme)
  return theme
}
