import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Dialog } from './Dialog'

describe('Dialog', () => {
  it('renders title and calls close on Escape', () => {
    const onClose = vi.fn()
    render(<Dialog open title="Confirm" description="Are you sure?" onClose={onClose}><button>Confirm</button></Dialog>)
    expect(screen.getByRole('heading', { name: 'Confirm' })).toBeInTheDocument()
    const dialog = screen.getByRole('dialog', { hidden: true })
    fireEvent(dialog, new Event('cancel', { bubbles: true, cancelable: true }))
    expect(onClose).toHaveBeenCalled()
  })
})
