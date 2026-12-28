import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { getStoredTheme, resolveInitialTheme, THEME_STORAGE_KEY } from './theme'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  sessionStorage.clear()
  delete window.Telegram
  delete document.documentElement.dataset.theme
})

function stubTelegram(colorScheme: 'light' | 'dark') {
  window.Telegram = {
    WebApp: {
      colorScheme, themeParams: {}, initData: '',
      ready: () => {}, expand: () => {},
    },
  }
}

describe('theme resolution', () => {
  it('defaults to Telegram colorScheme', () => {
    stubTelegram('dark')
    expect(resolveInitialTheme()).toBe('dark')
  })

  it('stored manual choice overrides Telegram', () => {
    stubTelegram('dark')
    localStorage.setItem(THEME_STORAGE_KEY, 'light')
    expect(resolveInitialTheme()).toBe('light')
    expect(getStoredTheme()).toBe('light')
  })

  it('ignores invalid stored values', () => {
    localStorage.setItem(THEME_STORAGE_KEY, 'sepia')
    expect(getStoredTheme()).toBeNull()
    expect(resolveInitialTheme()).toBe('light')
  })
})

describe('theme toggle in header', () => {
  it('renders moon beside TEST badge in light mode and flips to dark sun', () => {
    render(<App />)
    const badge = screen.getByText(/TEST/)
    const toggle = screen.getByRole('button', { name: 'Switch to dark mode' })
    expect(badge.parentElement).toContainElement(toggle)
    expect(toggle.querySelector('[data-icon="moon"]')).not.toBeNull()
    expect(document.documentElement.dataset.theme).toBe('light')

    fireEvent.click(toggle)
    const sun = screen.getByRole('button', { name: 'Switch to light mode' })
    expect(sun.querySelector('[data-icon="sun"]')).not.toBeNull()
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')

    fireEvent.click(sun)
    expect(screen.getByRole('button', { name: 'Switch to dark mode' })
      .querySelector('[data-icon="moon"]')).not.toBeNull()
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
  })

  it('starts dark with sun when Telegram scheme is dark', () => {
    stubTelegram('dark')
    render(<App />)
    expect(screen.getByRole('button', { name: 'Switch to light mode' })
      .querySelector('[data-icon="sun"]')).not.toBeNull()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })
})
