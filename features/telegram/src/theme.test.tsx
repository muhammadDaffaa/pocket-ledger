import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { getStoredTheme, getStoredThemeMode, resolveInitialTheme, THEME_STORAGE_KEY } from './theme'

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

  it('ignores invalid stored values, defaults to Sistem', () => {
    localStorage.setItem(THEME_STORAGE_KEY, 'sepia')
    expect(getStoredTheme()).toBeNull()
    expect(getStoredThemeMode()).toBe('system')
    expect(resolveInitialTheme()).toBe('light')
  })

  it('stored system follows Telegram scheme', () => {
    stubTelegram('dark')
    localStorage.setItem(THEME_STORAGE_KEY, 'system')
    expect(getStoredThemeMode()).toBe('system')
    expect(resolveInitialTheme()).toBe('dark')
  })
})

describe('theme toggle in header', () => {
  it('cycles Sistem -> Terang -> Gelap -> Sistem', () => {
    render(<App />)
    const badge = screen.getByText(/TEST/)
    const toggle = screen.getByRole('button',
      { name: 'Tema: Sistem. Ketuk untuk Terang' })
    expect(badge.parentElement).toContainElement(toggle)
    expect(toggle.querySelector('[data-icon="monitor"]')).not.toBeNull()
    expect(document.documentElement.dataset.theme).toBe('light')

    fireEvent.click(toggle)
    const terang = screen.getByRole('button',
      { name: 'Tema: Terang. Ketuk untuk Gelap' })
    expect(terang.querySelector('[data-icon="sun"]')).not.toBeNull()
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')

    fireEvent.click(terang)
    const gelap = screen.getByRole('button',
      { name: 'Tema: Gelap. Ketuk untuk Sistem' })
    expect(gelap.querySelector('[data-icon="moon"]')).not.toBeNull()
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')

    fireEvent.click(gelap)
    expect(screen.getByRole('button',
      { name: 'Tema: Sistem. Ketuk untuk Terang' })).toBeInTheDocument()
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system')
  })

  it('Sistem starts dark when Telegram scheme is dark', () => {
    stubTelegram('dark')
    render(<App />)
    expect(screen.getByRole('button',
      { name: 'Tema: Sistem. Ketuk untuk Terang' })).toBeInTheDocument()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })
})
