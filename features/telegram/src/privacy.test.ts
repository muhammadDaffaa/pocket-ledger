import { afterEach, describe, expect, it } from 'vitest'
import {
  compactIdr, idr, idrRaw, isMasked, MASK_STORAGE_KEY, money,
  resetMaskedForTests, setMasked, signedIdr, toggleMasked,
} from './privacy'

afterEach(() => { resetMaskedForTests(); localStorage.clear() })

describe('balance mask', () => {
  it('defaults visible and formats real amounts', () => {
    expect(isMasked()).toBe(false)
    expect(idr(4_269_835)).toBe('Rp4.269.835')
    expect(idr(-115_475_834)).toBe('-Rp115.475.834')
    expect(money(4999, 'USD')).toBe('$49.99')
    expect(compactIdr(500_000)).toBe('500rb')
  })

  it('masks with fixed width: no digit-count or sign leak', () => {
    setMasked(true)
    expect(idr(0)).toBe('Rp••••••')
    expect(idr(999)).toBe('Rp••••••')
    expect(idr(-115_475_834)).toBe('Rp••••••')
    expect(signedIdr(-50_000)).toBe('Rp••••••')
    expect(money(4999, 'USD')).toBe('$••••')
    expect(compactIdr(4_185_669)).toBe('•••')
  })

  it('idrRaw stays real for typed/confirm/toast exceptions', () => {
    setMasked(true)
    expect(idrRaw(50_000)).toBe('Rp50.000')
  })

  it('persists preference and toggles back', () => {
    toggleMasked()
    expect(isMasked()).toBe(true)
    expect(localStorage.getItem(MASK_STORAGE_KEY)).toBe('1')
    toggleMasked()
    expect(isMasked()).toBe(false)
    expect(localStorage.getItem(MASK_STORAGE_KEY)).toBeNull()
  })
})
