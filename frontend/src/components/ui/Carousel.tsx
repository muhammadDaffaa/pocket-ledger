import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'

export function Carousel({
  label,
  children,
  className = '',
}: {
  label: string
  children: ReactNode
  className?: string
}) {
  const viewportRef = useRef<HTMLDivElement>(null)
  const [atStart, setAtStart] = useState(true)
  const [atEnd, setAtEnd] = useState(false)
  const [hasOverflow, setHasOverflow] = useState(false)

  const update = () => {
    const viewport = viewportRef.current
    if (!viewport) return
    setAtStart(viewport.scrollLeft <= 2)
    setAtEnd(viewport.scrollLeft + viewport.clientWidth >= viewport.scrollWidth - 2)
    setHasOverflow(viewport.scrollWidth > viewport.clientWidth + 2)
  }

  useEffect(() => {
    update()
    const viewport = viewportRef.current
    viewport?.addEventListener('scroll', update)
    window.addEventListener('resize', update)
    return () => {
      viewport?.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
    }
  }, [])

  const scroll = (direction: -1 | 1) => {
    const viewport = viewportRef.current
    if (!viewport) return
    viewport.scrollBy({
      left: viewport.clientWidth * 0.8 * direction,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    })
  }

  return (
    <div className="carousel-shell">
      <div ref={viewportRef} className={`carousel-viewport ${className}`} aria-label={label}>
        {children}
      </div>
      {hasOverflow && (
        <button type="button" className="carousel-arrow carousel-arrow-left" aria-label={`Previous ${label}`} onClick={() => scroll(-1)} disabled={atStart}>
          <ChevronLeft size={18} aria-hidden="true" />
        </button>
      )}
      {hasOverflow && (
        <button type="button" className="carousel-arrow carousel-arrow-right" aria-label={`Next ${label}`} onClick={() => scroll(1)} disabled={atEnd}>
          <ChevronRight size={18} aria-hidden="true" />
        </button>
      )}
    </div>
  )
}
