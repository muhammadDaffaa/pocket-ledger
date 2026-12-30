// Tambah v3 (rebuild Fase 4, 30 Dec 2026): bottom sheet v3 yang
// membungkus AddForm lama (logika tulis + Confirm tidak berubah).
// Aman keyboard: tinggi sheet mengikuti visualViewport, field
// fokus scroll ke tengah, tombol simpan nempel bawah (CSS
// .v3-sheet .pl-sticky di transaksi-v3.css).
import { useEffect, useRef, type ReactNode } from 'react'
import { Icon } from '../components/icons'
import './transaksi-v3.css'

export default function TambahSheetV3({ title, onClose, children }: {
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
      el.style.setProperty('--v3-vvh', `${height}px`)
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
    <div className="v3-sheet-backdrop" data-testid="v3-tambah-sheet">
      <div ref={sheetRef} className="v3-sheet" role="dialog"
        aria-modal="true" aria-label={title}>
        <div className="v3-sheet-head">
          <span className="v3-sheet-grip" aria-hidden="true" />
          <button type="button" className="v3-icon-btn"
            aria-label="Tutup tambah transaksi" onClick={onClose}>
            <Icon name="x" size={20} />
          </button>
        </div>
        <div className="v3-sheet-body">{children}</div>
      </div>
    </div>
  )
}
