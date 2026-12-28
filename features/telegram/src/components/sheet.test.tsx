import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Sheet, { EditorSheet } from './Sheet'

afterEach(cleanup)

function Harness({ onConfirm, onCancel }: {
  onConfirm: () => void; onCancel: () => void
}) {
  const [open, setOpen] = useState(false)
  return (<div>
    <button onClick={() => setOpen(true)}>Open</button>
    <Sheet open={open} title="Delete transaction?"
      description="This cannot be undone."
      confirmLabel="Delete" danger
      onConfirm={() => { onConfirm(); setOpen(false) }}
      onCancel={() => { onCancel(); setOpen(false) }} />
  </div>)
}

function openSheet() {
  const onConfirm = vi.fn(); const onCancel = vi.fn()
  render(<Harness onConfirm={onConfirm} onCancel={onCancel} />)
  const opener = screen.getByText('Open')
  opener.focus()
  fireEvent.click(opener)
  return { onConfirm, onCancel, opener }
}

describe('Sheet (confirm replacement)', () => {
  it('renders modal dialog labelled by title, focus starts on Cancel', () => {
    openSheet()
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog).toHaveAccessibleName('Delete transaction?')
    expect(screen.getByText('Cancel')).toHaveFocus()
    expect(screen.getByText('Delete')).toHaveClass('pl-btn-danger')
  })
  it('Esc cancels and returns focus to opener', () => {
    const { onCancel, opener } = openSheet()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onCancel).toHaveBeenCalledOnce()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })
  it('backdrop click cancels, dialog click does not', () => {
    const { onCancel } = openSheet()
    fireEvent.click(screen.getByRole('dialog'))
    expect(onCancel).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('pl-sheet-backdrop'))
    expect(onCancel).toHaveBeenCalledOnce()
  })
  it('confirm fires onConfirm only', () => {
    const { onConfirm, onCancel } = openSheet()
    fireEvent.click(screen.getByText('Delete'))
    expect(onConfirm).toHaveBeenCalledOnce()
    expect(onCancel).not.toHaveBeenCalled()
  })
  it('Tab trap cycles between Cancel and confirm', () => {
    openSheet()
    const cancel = screen.getByText('Cancel')
    const confirm = screen.getByText('Delete')
    confirm.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(cancel).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
    expect(confirm).toHaveFocus()
  })
  it('locks body scroll while open and restores after', () => {
    openSheet()
    expect(document.body.style.overflow).toBe('hidden')
    fireEvent.click(screen.getByText('Cancel'))
    expect(document.body.style.overflow).toBe('')
  })
  it('renders nothing when closed', () => {
    render(<Sheet open={false} title="T" confirmLabel="OK"
      onConfirm={() => {}} onCancel={() => {}} />)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('EditorSheet (RYUX RX-A11Y-03)', () => {
  it('Esc closes, Tab traps, initial focus in dialog', () => {
    const onClose = vi.fn()
    render(<EditorSheet label="Edit account BCA" onClose={onClose}>
      <input aria-label="Account name" />
      <button>Save account</button>
    </EditorSheet>)
    const input = screen.getByLabelText('Account name')
    expect(input).toHaveFocus()
    const save = screen.getByText('Save account')
    save.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(input).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
  it('Esc does not close while busy', () => {
    const onClose = vi.fn()
    render(<EditorSheet label="Edit" busy onClose={onClose}>
      <button>Save</button>
    </EditorSheet>)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
  })
})
