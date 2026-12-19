import { useSyncExternalStore } from 'react'

/** Balance mask (privacy eye, 19 Dec 2026).
 *
 * One global switch for the whole Mini App: when on, every rendered
 * money amount is replaced by a fixed-width mask (no digit-count or
 * sign leak) — hero, safe-to-spend, accounts, liabilities, monthly,
 * budget, recurring, recent, settings, Add-form option balances and
 * impact previews, confirmation balance-after / category-remaining.
 *
 * Deliberately still visible (error prevention beats privacy at the
 * moment Alex is typing/confirming his own entry):
 * - numbers in input fields and the typed-amount preview,
 * - the entered amount on the confirmation card / queue rows,
 * - success/fail toasts and native delete confirmations
 *   (transient, user-initiated verification popups).
 * Percentages, counts, dates and the public FX rate stay visible.
 * Preference persists in localStorage; default is visible. */

export const MASK_STORAGE_KEY = 'pl-mask-balances'
export const IDR_MASK = 'Rp••••••'
export const USD_MASK = '$••••'

function loadInitial(): boolean {
  try { return localStorage.getItem(MASK_STORAGE_KEY) === '1' }
  catch { return false }
}

let masked = loadInitial()
const listeners = new Set<() => void>()

export function isMasked(): boolean { return masked }

export function setMasked(next: boolean) {
  if (next === masked) return
  masked = next
  try {
    if (next) localStorage.setItem(MASK_STORAGE_KEY, '1')
    else localStorage.removeItem(MASK_STORAGE_KEY)
  } catch { /* private mode: session-only mask */ }
  listeners.forEach((fn) => fn())
}

export function toggleMasked() { setMasked(!masked) }

/** Test-only reset so suites do not leak mask state between cases. */
export function resetMaskedForTests() {
  masked = false
  try { localStorage.removeItem(MASK_STORAGE_KEY) } catch { /* ignore */ }
  listeners.forEach((fn) => fn())
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

/** Subscribe a component to mask changes (App root re-renders the
 *  whole tree, so child formatters pick the new state up). */
export function useMasked(): boolean {
  return useSyncExternalStore(subscribe, isMasked, () => false)
}

/** Real IDR formatting, never masked. Use only for the deliberate
 *  exceptions above (typed/confirming amount, toasts, dialogs). */
export const idrRaw = (n: number) =>
  (n < 0 ? '-Rp' : 'Rp') + Math.abs(n).toLocaleString('id-ID')

/** Display IDR formatting, masked when privacy eye is on. */
export const idr = (n: number) => (masked ? IDR_MASK : idrRaw(n))

/** Signed display delta; masked drops the sign too. */
export const signedIdr = (n: number) =>
  masked ? IDR_MASK : (n > 0 ? '+' : '') + idrRaw(n)

/** Display money by currency. USD accounts store cents. */
export const money = (n: number, currency?: string) => {
  if (currency === 'USD') {
    if (masked) return USD_MASK
    return `${n < 0 ? '-' : ''}$${Math.floor(Math.abs(n) / 100).toLocaleString('en-US')}.${String(Math.abs(n) % 100).padStart(2, '0')}`
  }
  return idr(n)
}

/** Compact calendar-cell amount; masked cells show dots only. */
export const compactIdr = (n: number) => {
  if (masked) return '•••'
  if (n >= 1_000_000) return `${(n / 1_000_000).toLocaleString('id-ID', { maximumFractionDigits: 1 })}jt`
  if (n >= 1_000) return `${Math.round(n / 1_000)}rb`
  return String(n)
}
