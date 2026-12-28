import { Icon } from './components/icons'
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'

export type ToastKind = 'success' | 'error' | 'info'
type Toast = { id: number; kind: ToastKind; message: string }
type ToastApi = {
  success: (message: string) => void
  error: (message: string) => void
  info: (message: string) => void
}

const ToastContext = createContext<ToastApi>({
  success: () => {}, error: () => {}, info: () => {},
})

export function useToast(): ToastApi {
  return useContext(ToastContext)
}

const ICON: Record<ToastKind, 'check' | 'x' | 'info'> = { success: 'check', error: 'x', info: 'info' }

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => {
    setToasts((list) => list.filter((t) => t.id !== id))
  }, [])

  const push = useCallback((kind: ToastKind, message: string) => {
    const id = nextId.current++
    setToasts((list) => [...list.slice(-3), { id, kind, message }])
    // Success/info auto-dismiss; errors stay until the user closes them so a
    // failure can never scroll by unseen.
    if (kind !== 'error') {
      window.setTimeout(() => dismiss(id), 3500)
    }
  }, [dismiss])

  const api: ToastApi = {
    success: useCallback((m: string) => push('success', m), [push]),
    error: useCallback((m: string) => push('error', m), [push]),
    info: useCallback((m: string) => push('info', m), [push]),
  }

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="pl-toast-stack" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`pl-toast pl-toast-${t.kind}`}
            role={t.kind === 'error' ? 'alert' : 'status'}
            data-testid={`toast-${t.kind}`}>
            <span className="pl-toast-icon"><Icon name={ICON[t.kind]} size={18} /></span>
            <span className="pl-toast-msg">{t.message}</span>
            <button type="button" className="pl-toast-close" aria-label="Dismiss notification"
              onClick={() => dismiss(t.id)}>✕</button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
