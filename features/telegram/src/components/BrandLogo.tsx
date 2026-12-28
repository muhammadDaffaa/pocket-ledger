import bcaLogo from '../assets/brand/bca.svg'
import gopayLogo from '../assets/brand/gopay.svg'
import jagoLogo from '../assets/brand/jago.svg'
import plnLogo from '../assets/brand/pln.svg'
import xlLogo from '../assets/brand/xl-satu.svg'

// BrandLogo (G3): identifies Alex's own accounts/obligations.
// Assets vendored from idn-finlogos v2.5.2 under CC BY-NC 4.0
// (personal, non-commercial use only); see assets/brand/NOTICE.md.
// Trademarks belong to their owners; no endorsement implied.
export const BRAND_LOGO_ATTRIBUTION =
  'Brand logos from idn-finlogos (github.com/hafidznoor/idn-finlogos), '
  + 'licensed CC BY-NC 4.0. Trademarks belong to their respective owners.'

export function BrandLogoAttribution() {
  return <p className="pl-brand-attribution">{BRAND_LOGO_ATTRIBUTION}</p>
}

const BRANDS: { match: string; brand: string; src: string }[] = [
  { match: 'bca', brand: 'BCA', src: bcaLogo },
  { match: 'jago', brand: 'Bank Jago', src: jagoLogo },
  { match: 'gopay', brand: 'GoPay', src: gopayLogo },
  { match: 'pln', brand: 'PLN', src: plnLogo },
  { match: 'xl', brand: 'XL', src: xlLogo },
]

export function brandForName(name: string) {
  const n = name.toLowerCase()
  return BRANDS.find((b) => n.includes(b.match)) ?? null
}

export default function BrandLogo({ name, size = 36, decorative }: {
  name: string; size?: number; decorative?: boolean
}) {
  const brand = brandForName(name)
  const style = { width: size, height: size }
  if (!brand) {
    const initial = (name.trim()[0] ?? '?').toUpperCase()
    return (
      <span className="pl-brand pl-brand-fallback" style={style}
        role={decorative ? undefined : 'img'}
        aria-hidden={decorative || undefined}
        aria-label={decorative ? undefined : name}>{initial}</span>
    )
  }
  return (
    <span className="pl-brand" style={style}>
      <img src={brand.src} alt={decorative ? '' : brand.brand}
        aria-hidden={decorative || undefined} />
    </span>
  )
}
