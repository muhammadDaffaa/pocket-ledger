import { useEffect, useId, useRef, type ReactNode, type RefObject } from 'react'
import { Button } from './primitives'

// Sheet (G3): accessible replacement for native confirm().
// Safe default: initial focus on Cancel; destructive actions need
// an explicit tap on the danger confirm button. Esc and backdrop
// both cancel. Focus is trapped while open and returned to the
// opener on close; body scroll is locked while open.
export interface SheetProps {
  open: boolean
  title: string
  description?: string
  confirmLabel: string
  cancelLabel?: string
  danger?: boolean
  onConfirm: () => void
  onCancel: () => void
}

export default function Sheet({ open, title, description, confirmLabel,
  cancelLabel = 'Cancel', danger, onConfirm, onCancel }: SheetProps) {
  const titleId = useId()
  const descId = useId()
  const dialogRef = useRef<HTMLDivElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  const onCancelRef = useRef(onCancel)
  onCancelRef.current = onCancel

  useDialogTrap(open, dialogRef, onCancelRef, cancelRef)

  if (!open) return null
  return (
    <div className="pl-sheet-backdrop" data-testid="pl-sheet-backdrop"
      onClick={onCancel}>
      <div ref={dialogRef} className="pl-sheet" role="dialog"
        aria-modal="true" aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        onClick={(e) => e.stopPropagation()}>
        <h3 id={titleId} className="pl-sheet-title">{title}</h3>
        {description && (
          <p id={descId} className="pl-sheet-desc">{description}</p>
        )}
        <div className="pl-sheet-actions">
          <Button ref={cancelRef} variant="secondary"
            onClick={onCancel}>{cancelLabel}</Button>
          <Button variant={danger ? 'danger' : 'primary'}
            onClick={onConfirm}>{confirmLabel}</Button>
        </div>
      </div>
    </div>
  )
}

// Shared modal behavior (RYUX RX-A11Y-03): Esc cancels, Tab is
// trapped inside, body scroll locks, focus returns to the opener.
export function useDialogTrap(open: boolean,
  dialogRef: RefObject<HTMLDivElement | null>,
  onCancelRef: RefObject<() => void>,
  initialFocusRef?: RefObject<HTMLElement | null>) {
  const openerRef = useRef<Element | null>(null)
  useEffect(() => {
    if (!open) return
    openerRef.current = document.activeElement
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    if (initialFocusRef?.current) initialFocusRef.current.focus()
    else dialogRef.current?.querySelector<HTMLElement>(
      'input:not([disabled]), select:not([disabled]), '
      + 'textarea:not([disabled]), button:not([disabled])')?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onCancelRef.current()
        return
      }
      if (e.key !== 'Tab' || !dialogRef.current) return
      const focusables = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), '
        + 'select:not([disabled]), textarea:not([disabled]), '
        + '[tabindex]:not([tabindex="-1"])'))
      if (focusables.length === 0) return
      const first = focusables[0]
      const last = focusables[focusables.length - 1]
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault(); last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault(); first.focus()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      document.body.style.overflow = prevOverflow
      const opener = openerRef.current
      if (opener instanceof HTMLElement) opener.focus()
    }
  }, [open, dialogRef, onCancelRef, initialFocusRef])
}

// EditorSheet: form dialogs (account/category/goal/suggestion)
// with the same modal behavior as Sheet. Backdrop/Esc close only
// when not busy, matching the previous editor behavior.
export function EditorSheet({ label, busy, onClose, children }: {
  label: string; busy?: boolean; onClose: () => void; children: ReactNode
}) {
  const dialogRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef(onClose)
  closeRef.current = () => { if (!busy) onClose() }
  useDialogTrap(true, dialogRef, closeRef)
  return (
    <div className="pl-sheet-backdrop" onClick={() => !busy && onClose()}>
      <div ref={dialogRef} className="pl-sheet" role="dialog"
        aria-modal="true" aria-label={label}
        onClick={(e) => e.stopPropagation()}>
        {children}
      </div>
    </div>
  )
}
