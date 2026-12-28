import type { ReactNode } from 'react'
import ajaibLogo from '../assets/brand/ajaib.png'
import bcaLogo from '../assets/brand/bca.png'
import gopayLogo from '../assets/brand/gopay.png'
import jagoLogo from '../assets/brand/jago.png'
import plnLogo from '../assets/brand/pln.svg'
import stockbitLogo from '../assets/brand/stockbit.png'
import tafLogo from '../assets/brand/taf.svg'
import xlLogo from '../assets/brand/xl.png'

// BrandLogo (G3, expanded post-G8): identifies Alex's own
// accounts/obligations. Assets vendored from idn-finlogos under
// CC BY-NC 4.0 (personal, non-commercial use only); see
// assets/brand/NOTICE.md. Trademarks belong to their owners; no
// endorsement implied. Accounts without a brand logo get an
// intentional monogram/glyph chip, never a broken-looking blank.
export const BRAND_LOGO_ATTRIBUTION =
  'Brand logos from idn-finlogos (github.com/hafidznoor/idn-finlogos), '
  + 'licensed CC BY-NC 4.0. Trademarks belong to their respective owners.'

export function BrandLogoAttribution() {
  return <p className="pl-brand-attribution">{BRAND_LOGO_ATTRIBUTION}</p>
}

// Order matters: specific before generic (xl satu/home before xl;
// car debt/cicilan mobil -> TAF leasing).
const BRANDS: { matches: string[]; brand: string; src: string }[] = [
  { matches: ['xl satu', 'xl home'], brand: 'XL Satu', src: xlLogo },
  { matches: ['taf', 'toyota astra', 'cicilan mobil', 'car debt'],
    brand: 'TAF Toyota Astra Finance', src: tafLogo },
  { matches: ['bca'], brand: 'BCA', src: bcaLogo },
  { matches: ['jago'], brand: 'Bank Jago', src: jagoLogo },
  { matches: ['gopay'], brand: 'GoPay', src: gopayLogo },
  { matches: ['pln'], brand: 'PLN', src: plnLogo },
  { matches: ['xl'], brand: 'XL', src: xlLogo },
  { matches: ['ajaib'], brand: 'Ajaib', src: ajaibLogo },
  { matches: ['stockbit'], brand: 'Stockbit', src: stockbitLogo },
]

export function brandForName(name: string, description?: string | null) {
  const n = `${name} ${description ?? ''}`.toLowerCase()
  return BRANDS.find((b) => b.matches.some((m) => n.includes(m))) ?? null
}

// Two-letter monogram: first letters of first two words
// (KAS FISIK -> KF, Calm Fund -> CF, RDN -> RD, Hutang -> HU).
export function monogramFor(name: string): string {
  const words = name.trim().split(/[^A-Za-z0-9]+/).filter(Boolean)
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase()
  return (words[0] ?? '?').slice(0, 2).toUpperCase()
}

// Data palette (documented exception, Phase 1): fixed chip palette harmonious with sage/forest/lime. White text
// contrast (WCAG, computed): #174e43 9.51, #2e6b4f 6.30,
// #4a7c59 4.86, #5b7553 5.10, #7a6c3f 5.19, #8a5a3b 5.82,
// #3f6b6b 5.95, #546e7a 5.40, #6b5b73 6.23, #7d4a4a 7.12.
// All >= 4.5:1 and theme-independent (fixed chip color).
export const CHIP_PALETTE = [
  '#174e43', '#2e6b4f', '#4a7c59', '#5b7553', '#7a6c3f',
  '#8a5a3b', '#3f6b6b', '#546e7a', '#6b5b73', '#7d4a4a',
]

export function chipColorFor(name: string): string {
  let hash = 0
  for (const ch of name.trim().toLowerCase()) {
    hash = (hash * 31 + ch.charCodeAt(0)) >>> 0
  }
  return CHIP_PALETTE[hash % CHIP_PALETTE.length]
}

// Original simple stroke glyphs for non-brand account kinds.
const GLYPHS: { matches: string[]; path: ReactNode }[] = [
  { matches: ['kas fisik', 'cash', 'uang tunai'],
    path: (<><rect x="3" y="7" width="18" height="10" rx="2" />
      <circle cx="12" cy="12" r="2.6" /></>) },
  { matches: ['calm fund'],
    path: (<><path d="M5 19c0-8 5-13 14-14-1 9-6 14-14 14Z" />
      <path d="M5 19c3-5 7-9 11-11" /></>) },
  { matches: ['rdn', 'broker', 'saham', 'stockbit', 'ajaib'],
    path: (<><path d="M4 4v16h16" /><path d="m7 15 4-5 3 3 5-7" /></>) },
  { matches: ['hutang'],
    path: (<><circle cx="12" cy="12" r="8" />
      <path d="M12 7v10M15 9.5c-.6-1-1.7-1.5-3-1.5-1.7 0-3 .9-3 2.2 0 3 6 1.4 6 4.1 0 1.3-1.3 2.2-3 2.2-1.3 0-2.4-.5-3-1.5" /></>) },
]

export function glyphFor(name: string, description?: string | null) {
  const n = `${name} ${description ?? ''}`.toLowerCase()
  return GLYPHS.find((g) => g.matches.some((m) => n.includes(m))) ?? null
}

export default function BrandLogo({ name, description, size = 36, decorative }: {
  name: string; description?: string | null; size?: number; decorative?: boolean
}) {
  const brand = brandForName(name, description)
  const style = { width: size, height: size }
  if (!brand) {
    const glyph = glyphFor(name, description)
    return (
      <span className="pl-brand pl-brand-fallback"
        style={{ ...style, background: chipColorFor(name), color: 'var(--accent-text)',
          fontSize: Math.round(size * 0.38) }}
        role={decorative ? undefined : 'img'}
        aria-hidden={decorative || undefined}
        aria-label={decorative ? undefined : name}>
        {glyph
          ? <svg viewBox="0 0 24 24" width={size * 0.62} height={size * 0.62}
              fill="none" stroke="currentColor" strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round"
              aria-hidden="true">{glyph.path}</svg>
          : monogramFor(name)}
      </span>
    )
  }
  return (
    <span className="pl-brand" style={style}>
      <img src={brand.src} decoding="async" alt={decorative ? '' : brand.brand}
        aria-hidden={decorative || undefined} />
    </span>
  )
}
