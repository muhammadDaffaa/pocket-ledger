import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Telegram Mini App foundation', () => {
  it('renders loading and then authoritative API health', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ status: 'ok' }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )))

    render(<App />)
    expect(screen.getByText('Loading Pocket Ledger...')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Home' })).toBeInTheDocument())
  })

  it('renders a controlled API error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'synthetic unavailable' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } },
    )))

    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('API health request failed: 503')
  })

  it('keeps Add disabled and exposes mobile navigation', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ status: 'ok' }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )))

    render(<App />)
    expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled()
    expect(screen.getByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument()
  })
})
