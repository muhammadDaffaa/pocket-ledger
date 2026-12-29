// Add bottom sheet (Fase 4, 29 Dec 2026): wraps the existing
// AddForm (write logic + Confirm flow untouched) in a bottom sheet.
// Keyboard safety: sheet height follows visualViewport so the
// on-screen keyboard never covers the focused input or the sticky
// action bar; focused fields scroll into view inside the sheet.
import { useEffect, useRef, type ReactNode } from 'react'
import { Icon } from '../components/icons'
import './fase4.css'

export default function AddSheet({ title, onClose, children }: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const sheetRef = useRef<HTMLDivElement>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  useEffect(() => {
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const vv = window.visualViewport
    const applyViewport = () => {
      const el = sheetRef.current
      if (!el) return
      const height = vv ? vv.height : window.innerHeight
      el.style.setProperty('--pl2-vvh', `${height}px`)
    }
    applyViewport()
    vv?.addEventListener('resize', applyViewport)
    vv?.addEventListener('scroll', applyViewport)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCloseRef.current()
    }
    document.addEventListener('keydown', onKey)
    const onFocusIn = (e: FocusEvent) => {
      const target = e.target as HTMLElement
      window.setTimeout(() => target.scrollIntoView?.({
        block: 'center', behavior: 'smooth',
      }), 250)
    }
    const el = sheetRef.current
    el?.addEventListener('focusin', onFocusIn)
    return () => {
      document.body.style.overflow = prevOverflow
      vv?.removeEventListener('resize', applyViewport)
      vv?.removeEventListener('scroll', applyViewport)
      document.removeEventListener('keydown', onKey)
      el?.removeEventListener('focusin', onFocusIn)
    }
  }, [])

  return (
    <div className="pl2-sheet-backdrop" data-testid="pl2-add-sheet-backdrop">
      <div ref={sheetRef} className="pl2-sheet" role="dialog"
        aria-modal="true" aria-label={title}>
        <div className="pl2-sheet-head">
          <span className="pl2-sheet-grip" aria-hidden="true" />
          <button type="button" className="pl2-icon-btn"
            aria-label="Close add transaction" onClick={onClose}>
            <Icon name="x" size={20} />
          </button>
        </div>
        <div className="pl2-sheet-body">{children}</div>
      </div>
    </div>
  )
}
