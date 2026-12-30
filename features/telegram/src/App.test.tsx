import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// Without Telegram initData the shell shows a controlled error and
// the bottom navigation (incl. center Add) still renders.
describe('Telegram Mini App foundation', () => {
  it('shows controlled error outside Telegram', async () => {
    render(<App />)
    expect(await screen.findByRole('alert'))
      .toHaveTextContent('Open this Mini App from inside Telegram.')
  })

  it('exposes mobile navigation with center Add', () => {
    render(<App />)
    expect(screen.getByRole('navigation', { name: 'Main' }))
      .toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add transaction' }))
      .toBeInTheDocument()
    for (const label of ['Home', 'Transactions', 'Add', 'Budget', 'Perjalanan']) {
      expect(screen.getByText(label)).toBeInTheDocument()
    }
  })
})
