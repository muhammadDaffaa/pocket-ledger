// Quiet Wealth colorful match (30 Dec 2026): deterministic
// category colour + icon chips, matching the reference boards
// (orange/blue/green/amber circular icon chips, jade/amber weekly
// cash-flow bars, colourful donut). Colour is derived from the
// category name keywords, with a stable hash fallback — never
// from amounts, so a category keeps its colour everywhere
// (Home recent, Transactions, Budget, Analytics, Add grid).
import { Icon, type IconName } from './components/icons'

export type CategoryVisual = {
  icon: IconName; fg: string; bg: string; bar: string
}

const V = (icon: IconName, fg: string, bg: string): CategoryVisual =>
  ({ icon, fg, bg, bar: fg })

// Reference palette: pine / jade / amber / terracotta / blue-grey
// plus the chip hues on the reference boards (orange, blue,
// green, violet, rose). bg = soft tint of fg for light surfaces;
// dark theme overrides chip bg via CSS color-mix (tokens-v3.css).
const RULES: { keys: string[]; visual: CategoryVisual }[] = [
  { keys: ['salary', 'gaji', 'income', 'bonus', 'thr'],
    visual: V('coins', '#2E7D5B', '#DDEEE3') },
  { keys: ['dividend', 'dividen', 'invest', 'saham', 'stock',
      'financial allocation', 'alokasi', 'wealth', 'rdpu',
      'reksa', 'mutual'],
    visual: V('trending', '#183B32', '#D8E6DC') },
  { keys: ['grocer', 'supermarket', 'belanja dapur', 'sembako'],
    visual: V('cart', '#C05B2E', '#F7E3D3') },
  { keys: ['food', 'makan', 'coffee', 'kopi', 'restaurant',
      'resto', 'kuliner', 'beverage', 'minum', 'lunch', 'dinner',
      'breakfast', 'snack', 'cafe'],
    visual: V('utensils', '#D97706', '#FBEED3') },
  { keys: ['transport', 'car ', 'mobil', 'fuel', 'bensin',
      'gojek', 'grab', 'ojek', 'tol', 'parkir', 'parking',
      'installment', 'cicilan', 'taf'],
    visual: V('car', '#2563A8', '#DCE9F5') },
  { keys: ['baby', 'anak', 'child', 'milk', 'susu', 'popok',
      'diaper', 'hamzah'],
    visual: V('baby', '#C2517A', '#F8E0E9') },
  { keys: ['health', 'kesehatan', 'obat', 'medicine', 'doctor',
      'dokter', 'hospital', 'rs ', 'vitamin', 'gym', 'fitness'],
    visual: V('health', '#B5503C', '#F6E0D8') },
  { keys: ['bill', 'tagihan', 'electric', 'listrik', 'pln',
      'water', 'air ', 'pdam', 'internet', 'wifi', 'xl',
      'pulsa', 'phone', 'telepon', 'utility', 'utilitas'],
    visual: V('zap', '#B98751', '#F3E7D3') },
  { keys: ['education', 'pendidikan', 'school', 'sekolah',
      'course', 'kursus', 'book', 'buku', 'tuition', 'spp'],
    visual: V('graduation', '#4F6FB5', '#E0E7F5') },
  { keys: ['shopping', 'belanja', 'fashion', 'baju', 'cloth'],
    visual: V('bag', '#7C5CBF', '#E9E2F7') },
  { keys: ['entertainment', 'hiburan', 'movie', 'film', 'game',
      'music', 'musik', 'netflix', 'spotify', 'streaming'],
    visual: V('clapper', '#8B5CA8', '#EFE3F5') },
  { keys: ['charity', 'sedekah', 'zakat', 'donasi', 'donation',
      'infaq', 'gift', 'hadiah', 'uang saku'],
    visual: V('heart', '#C05B7A', '#F8E2EA') },
  { keys: ['core', 'living', 'household', 'rumah tangga',
      'home', 'rent', 'sewa', 'kontrakan', 'kos'],
    visual: V('home', '#2F7D6B', '#D9ECE5') },
  { keys: ['saving', 'tabungan', 'emergency', 'darurat', 'goal',
      'target'],
    visual: V('piggy', '#5E8A72', '#E1EEE4') },
  { keys: ['debt', 'utang', 'credit card', 'kartu kredit', 'cc ',
      'loan', 'pinjaman', 'repay'],
    visual: V('landmark', '#8A5F33', '#F0E4D2') },
  { keys: ['transfer', 'top up', 'topup', 'e-wallet', 'ewallet',
      'gopay', 'ovo', 'dana'],
    visual: V('flow', '#5B7A8C', '#E0E9EE') },
  { keys: ['wife', 'istri', 'reimburse'],
    visual: V('heart', '#B5658F', '#F6E3ED') },
  { keys: ['travel', 'liburan', 'holiday', 'vacation', 'hotel',
      'flight', 'tiket'],
    visual: V('plane', '#2E7DA8', '#DAECF5') },
]

const FALLBACK: CategoryVisual[] = [
  V('receipt', '#183B32', '#D8E6DC'),
  V('receipt', '#D97706', '#FBEED3'),
  V('receipt', '#2563A8', '#DCE9F5'),
  V('receipt', '#5E8A72', '#E1EEE4'),
  V('receipt', '#B5503C', '#F6E0D8'),
  V('receipt', '#7C5CBF', '#E9E2F7'),
  V('receipt', '#B98751', '#F3E7D3'),
  V('receipt', '#5B7A8C', '#E0E9EE'),
]

export function categoryVisual(name: string | null | undefined,
  seed?: string): CategoryVisual {
  const n = ` ${(name ?? '').toLowerCase()} `
  for (const rule of RULES) {
    if (rule.keys.some((k) => n.includes(k))) return rule.visual
  }
  const s = (seed ?? name ?? 'other').toLowerCase()
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0
  return FALLBACK[h % FALLBACK.length]
}

/** Donut / stacked palette: pine, jade, amber, terracotta,
 *  blue-grey, violet, rose, sage — reference Expense Breakdown. */
export const DONUT_COLORS = ['#183B32', '#7FB69E', '#D9A05B',
  '#C96F4A', '#5B7A8C', '#8B5CA8', '#C2517A', '#A8C5B1']

export function CategoryChip({ name, seed, size = 40 }: {
  name: string | null | undefined; seed?: string; size?: number
}) {
  const v = categoryVisual(name, seed)
  return (
    <span className="qw-cat-chip" aria-hidden="true"
      data-cat-icon={v.icon}
      style={{
        width: size, height: size, color: v.fg,
        // CSS var lets dark theme soften the tint (tokens-v3.css)
        ['--qw-chip-bg' as string]: v.bg,
        ['--qw-chip-fg' as string]: v.fg,
      }}>
      <Icon name={v.icon} size={Math.round(size * 0.52)} />
    </span>
  )
}

/** Leaf/sprout motif for hero cards (reference: sprout line-art
 *  bottom-right of the pine gradient hero). Decorative only. */
export function HeroLeaf() {
  return (
    <svg className="qw-hero-leaf" viewBox="0 0 120 90"
      aria-hidden="true" focusable="false">
      <path d="M14 84 C40 62 66 44 104 18" fill="none"
        strokeWidth="3" strokeLinecap="round" />
      <path d="M52 56 C44 40 48 26 62 16 C68 32 64 48 52 56 Z" />
      <path d="M76 40 C72 24 80 10 96 4 C98 20 90 34 76 40 Z" />
      <path d="M34 68 C24 56 24 42 34 32 C42 44 42 58 34 68 Z" />
    </svg>
  )
}

export type FlowBucket = {
  label: string; income: number; expense: number
}

/** Weekly paired bars (jade income / amber expense) like the
 *  reference Cash Flow This Month W1–W4. Heights from real
 *  bucket values only; caller supplies buckets or falls back. */
export function FlowBars({ buckets, incomeLabel, expenseLabel }: {
  buckets: FlowBucket[]; incomeLabel: string; expenseLabel: string
}) {
  const max = Math.max(1, ...buckets.flatMap(
    (b) => [b.income, b.expense]))
  return (
    <div className="qw-flowbars" role="img"
      aria-label={buckets.map((b) =>
        `${b.label}: ${incomeLabel} ${b.income}, `
        + `${expenseLabel} ${b.expense}`).join('; ')}>
      <div className="qw-flowbars-plot" aria-hidden="true">
        {buckets.map((b) => (
          <div key={b.label} className="qw-flowbars-group">
            <span className="qw-bar qw-bar-in"
              style={{ height: `${Math.max(3, (b.income / max) * 100)}%` }} />
            <span className="qw-bar qw-bar-out"
              style={{ height: `${Math.max(3, (b.expense / max) * 100)}%` }} />
          </div>
        ))}
      </div>
      <div className="qw-flowbars-labels" aria-hidden="true">
        {buckets.map((b) => <span key={b.label}>{b.label}</span>)}
      </div>
    </div>
  )
}

/** Editorial trend lines (reference Analytics): two series,
 *  jade vs amber, dots at points, soft area under first series. */
export function TrendLines({ series, labels, ariaLabel }: {
  series: { name: string; color: string; values: number[] }[]
  labels: string[]; ariaLabel: string
}) {
  const W = 320; const H = 110; const PAD = 8
  const all = series.flatMap((s) => s.values)
  const max = Math.max(1, ...all); const min = Math.min(0, ...all)
  const span = max - min || 1
  const pt = (v: number, i: number, n: number) => [
    PAD + (n <= 1 ? W / 2 : (i / (n - 1)) * (W - PAD * 2)),
    H - PAD - ((v - min) / span) * (H - PAD * 2),
  ] as const
  return (
    <div className="qw-trend">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel}
        preserveAspectRatio="none">
        {[0.25, 0.55, 0.85].map((f) => (
          <line key={f} x1={PAD} x2={W - PAD} y1={H * f} y2={H * f}
            className="qw-trend-grid" />))}
        {series.map((s, si) => {
          const pts = s.values.map((v, i) => pt(v, i, s.values.length))
          const d = pts.map(([x, y], i) =>
            `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
          return (
            <g key={s.name}>
              {si === 0 && pts.length > 1 && (
                <path d={`${d} L${pts[pts.length - 1][0]},${H - PAD} L${pts[0][0]},${H - PAD} Z`}
                  fill={s.color} opacity="0.14" />)}
              <path d={d} fill="none" stroke={s.color} strokeWidth="3"
                strokeLinejoin="round" strokeLinecap="round" />
              {pts.map(([x, y], i) => (
                <circle key={i} cx={x} cy={y} r="3.4" fill={s.color}
                  stroke="var(--v3-surface)" strokeWidth="1.6" />))}
            </g>
          )
        })}
      </svg>
      <div className="qw-flowbars-labels" aria-hidden="true">
        {labels.map((l, i) => <span key={`${l}-${i}`}>{l}</span>)}
      </div>
    </div>
  )
}

/** Colourful donut with centre label + legend (reference
 *  Expense Breakdown / Portfolio Allocation). */
export function Donut({ items, centerTop, centerBottom, ariaLabel }: {
  items: { name: string; value: number; color: string }[]
  centerTop: string; centerBottom: string; ariaLabel: string
}) {
  const total = items.reduce((a, x) => a + Math.max(0, x.value), 0)
  let off = 25
  return (
    <div className="qw-donut-wrap">
      <svg className="qw-donut" viewBox="0 0 42 42" role="img"
        aria-label={ariaLabel}>
        <circle cx="21" cy="21" r="15.9" fill="none"
          stroke="var(--v3-track)" strokeWidth="6" />
        {total > 0 && items.filter((x) => x.value > 0).map((x) => {
          const frac = x.value / total
          const el = (<circle key={x.name} cx="21" cy="21" r="15.9"
            fill="none" stroke={x.color} strokeWidth="6"
            strokeDasharray={`${frac * 100} ${100 - frac * 100}`}
            strokeDashoffset={off} />)
          off -= frac * 100; return el
        })}
        <text x="21" y="20" textAnchor="middle" fontSize="5"
          fontWeight="800" fill="var(--v3-text)">{centerTop}</text>
        <text x="21" y="25.5" textAnchor="middle" fontSize="3.4"
          fill="var(--v3-muted)">{centerBottom}</text>
      </svg>
      <ul className="qw-legend">
        {items.map((x) => (
          <li key={x.name}>
            <span className="qw-swatch" aria-hidden="true"
              style={{ background: x.color }} />
            <span>{x.name}</span>
            <b>{total > 0
              ? `${Math.round((x.value / total) * 100)}%` : '—'}</b>
          </li>))}
      </ul>
    </div>
  )
}
