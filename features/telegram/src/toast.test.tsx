import '@testing-library/jest-dom/vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider, useToast } from './toast'

function Harness() {
  const toast = useToast()
  return (<div>
    <button onClick={() => toast.success('Ceiling Lifestyle Rp500.000 saved')}>ok</button>
    <button onClick={() => toast.error('Failed: allocations exceed ceiling')}>bad</button>
  </div>)
}

afterEach(() => { cleanup(); vi.useRealTimers() })

describe('toast popup', () => {
  it('success popup shows then auto-dismisses after 3.5s', () => {
    vi.useFakeTimers()
    render(<ToastProvider><Harness /></ToastProvider>)
    fireEvent.click(screen.getByText('ok'))
    expect(screen.getByTestId('toast-success')).toHaveTextContent('Ceiling Lifestyle Rp500.000 saved')
    act(() => { vi.advanceTimersByTime(3600) })
    expect(screen.queryByTestId('toast-success')).not.toBeInTheDocument()
  })

  it('error popup stays until manually closed', () => {
    vi.useFakeTimers()
    render(<ToastProvider><Harness /></ToastProvider>)
    fireEvent.click(screen.getByText('bad'))
    const el = screen.getByTestId('toast-error')
    expect(el).toHaveAttribute('role', 'alert')
    act(() => { vi.advanceTimersByTime(30000) })
    expect(screen.getByTestId('toast-error')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Dismiss notification'))
    expect(screen.queryByTestId('toast-error')).not.toBeInTheDocument()
  })
})
