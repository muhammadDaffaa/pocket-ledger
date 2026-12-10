import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

type DialogProps = {
  open: boolean
  title: string
  description?: string
  children: ReactNode
  onClose: () => void
}

export function Dialog({ open, title, description, children, onClose }: DialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    const handleCancel = (event: Event) => {
      event.preventDefault()
      onClose()
    }
    dialog.addEventListener('cancel', handleCancel)
    return () => dialog.removeEventListener('cancel', handleCancel)
  }, [onClose])

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="dialog-title"
      aria-describedby={description ? 'dialog-description' : undefined}
      className="m-auto w-[min(420px,calc(100vw-32px))] rounded-xl border border-pocket-line bg-white p-0 text-pocket-ink shadow-2xl"
      onClose={onClose}
    >
      <div className="p-5">
        <h2 id="dialog-title" className="text-lg font-bold">{title}</h2>
        {description && <p id="dialog-description" className="mt-2 text-sm text-pocket-muted">{description}</p>}
        <div className="mt-4">{children}</div>
      </div>
    </dialog>
  )
}
