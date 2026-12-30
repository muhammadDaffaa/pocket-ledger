// Quiet Wealth colorful match (30 Dec 2026): deterministic
// category colour + icon chips, matching the reference boards
// (orange/blue/green/amber circular icon chips, jade/amber weekly
// cash-flow bars, colourful donut). Colour is derived from the
// category name keywords, with a stable hash fallback — never
// from amounts, so a category keeps its colour everywhere
// (Home recent, Transactions, Budget, Analytics, Add grid).
import { useId, useLayoutEffect, useRef, useState } from 'react'
import { Icon, type IconName } from './components/icons'
import { idr } from './privacy'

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
    visual: V('cart', '#A84E24', '#F7E3D3') },
  { keys: ['food', 'makan', 'coffee', 'kopi', 'restaurant',
      'resto', 'kuliner', 'beverage', 'minum', 'lunch', 'dinner',
      'breakfast', 'snack', 'cafe'],
    visual: V('utensils', '#B45309', '#FBEED3') },
  { keys: ['transport', 'car ', 'mobil', 'fuel', 'bensin',
      'gojek', 'grab', 'ojek', 'tol', 'parkir', 'parking',
      'installment', 'cicilan', 'taf'],
    visual: V('car', '#2563A8', '#DCE9F5') },
  { keys: ['baby', 'anak', 'child', 'milk', 'susu', 'popok',
      'diaper', 'hamzah'],
    visual: V('baby', '#A93E66', '#F8E0E9') },
  { keys: ['health', 'kesehatan', 'obat', 'medicine', 'doctor',
      'dokter', 'hospital', 'rs ', 'vitamin', 'gym', 'fitness'],
    visual: V('health', '#B5503C', '#F6E0D8') },
  { keys: ['bill', 'tagihan', 'electric', 'listrik', 'pln',
      'water', 'air ', 'pdam', 'internet', 'wifi', 'xl',
      'pulsa', 'phone', 'telepon', 'utility', 'utilitas'],
    visual: V('zap', '#8A5F33', '#F3E7D3') },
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
    visual: V('heart', '#A84A68', '#F8E2EA') },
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
    visual: V('heart', '#9C4A78', '#F6E3ED') },
  { keys: ['travel', 'liburan', 'holiday', 'vacation', 'hotel',
      'flight', 'tiket'],
    visual: V('plane', '#2E7DA8', '#DAECF5') },
]

const FALLBACK: CategoryVisual[] = [
  V('receipt', '#183B32', '#D8E6DC'),
  V('receipt', '#B45309', '#FBEED3'),
  V('receipt', '#2563A8', '#DCE9F5'),
  V('receipt', '#5E8A72', '#E1EEE4'),
  V('receipt', '#B5503C', '#F6E0D8'),
  V('receipt', '#7C5CBF', '#E9E2F7'),
  V('receipt', '#8A5F33', '#F3E7D3'),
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
  /** Exact date range for the tooltip, e.g. cycle week dates. */
  detail?: string
}


/** Nice axis ceiling (1/2/2.5/5/10 x 10^n) so ticks read like
 *  the reference 0 / 7.5M / 15M, never raw maxima. */
export function niceCeil(v: number): number {
  if (v <= 0) return 1
  const pow = 10 ** Math.floor(Math.log10(v))
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10]) {
    if (v <= m * pow) return m * pow
  }
  return 10 * pow
}
export function axisLabel(v: number): string {
  if (v === 0) return '0'
  if (v >= 1_000_000) {
    const m = v / 1_000_000
    return `${Number.isInteger(m) ? m : m.toFixed(1)}M`
  }
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${Math.round(v)}`
}
export function ChartLegend({ items }: {
  items: { name: string; color: string }[]
}) {
  return (
    <div className="qw-chart-legend" aria-hidden="true">
      {items.map((i) => (
        <span key={i.name}><i style={{ background: i.color }} />
          {i.name}</span>))}
    </div>
  )
}


/** Trendline overlay geometry: measured bar tops (offset layout,
 *  so the bar grow animation transform never skews points).
 *  Re-measured on resize / bucket change. Flat: line + dots
 *  only, no shadow, outline or glow. */
type TrendPt = { x: number; y: number }
type TrendGeom = { w: number; h: number;
  series: Record<string, TrendPt[]> }
function useBarTops(dep: string) {
  const wrapRef = useRef<HTMLDivElement | null>(null)
  const [geom, setGeom] = useState<TrendGeom>(
    { w: 0, h: 0, series: {} })
  useLayoutEffect(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const measure = () => {
      const series: Record<string, TrendPt[]> = {}
      wrap.querySelectorAll<HTMLElement>('[data-trend]')
        .forEach((el) => {
          let x = el.offsetWidth / 2
          let y = 0
          let node: HTMLElement | null = el
          while (node && node !== wrap) {
            x += node.offsetLeft
            y += node.offsetTop
            node = node.offsetParent as HTMLElement | null
            if (node && !wrap.contains(node)) break
          }
          const k = el.dataset.trend as string
          ;(series[k] ??= []).push({ x, y })
        })
      const next = { w: wrap.clientWidth,
        h: wrap.clientHeight, series }
      setGeom((prev) => JSON.stringify(prev)
        === JSON.stringify(next) ? prev : next)
    }
    measure()
    const ro = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(measure) : null
    ro?.observe(wrap)
    window.addEventListener('resize', measure)
    return () => {
      ro?.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [dep])
  return { wrapRef, geom }
}

function TrendOverlay({ geom, lines, active }: {
  geom: TrendGeom
  lines: { key: string; color: string;
    dot?: (i: number) => string }[]
  active: number | null
}) {
  if (!geom.w || !geom.h) return null
  return (
    <svg className="qw-trend-overlay" aria-hidden="true"
      focusable="false" viewBox={`0 0 ${geom.w} ${geom.h}`}>
      {lines.map((l) => {
        const pts = geom.series[l.key] ?? []
        if (pts.length === 0) return null
        return (
          <g key={l.key} data-trend-line={l.key}>
            {pts.length > 1 && (
              <polyline fill="none" stroke={l.color}
                strokeWidth="2.5" strokeLinejoin="round"
                strokeLinecap="round"
                points={pts.map((pt) =>
                  `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
                  .join(' ')} />)}
            {pts.map((pt, i) => (
              <circle key={i} cx={pt.x} cy={pt.y}
                r={active === i ? 5 : 3.5}
                fill={l.dot ? l.dot(i) : l.color} />))}
          </g>
        )
      })}
    </svg>
  )
}

/** Weekly paired bars (jade income / amber expense) like the
 *  reference Cash Flow This Month W1-W4. Heights from real
 *  bucket values only; caller supplies buckets or falls back.
 *  Each week is a real button: hover, keyboard focus or tap
 *  shows a tooltip with the exact cycle-week date range and
 *  exact income/expense (privacy mask honoured via idr()).
 *  Alex 30 Dec 2026: bars stay AND a trendline per parameter
 *  (jade income, amber expense) connects the bar tops. */
export function FlowBars({ buckets, incomeLabel, expenseLabel }: {
  buckets: FlowBucket[]; incomeLabel: string; expenseLabel: string
}) {
  const max = niceCeil(Math.max(1, ...buckets.flatMap(
    (b) => [b.income, b.expense])))
  const [active, setActive] = useState<number | null>(null)
  // A tap fires focus before click: without this, click would
  // toggle straight back off. Only a later second tap closes.
  const focusAt = useRef(0)
  const tipId = useId()
  const describe = (b: FlowBucket) =>
    `${b.label}${b.detail ? `, ${b.detail}` : ''}: `
    + `${incomeLabel} ${idr(b.income)}, `
    + `${expenseLabel} ${idr(b.expense)}`
  const cur = active == null ? null : buckets[active]
  const { wrapRef, geom } = useBarTops(JSON.stringify(buckets))
  return (
    <div className="qw-flowbars" role="group"
      aria-label={buckets.map(describe).join('; ')}>
      {cur && active != null && (
        <div className="qw-flow-tip" role="tooltip" id={tipId}
          data-align={active === 0 ? 'start'
            : active === buckets.length - 1 ? 'end' : 'center'}
          style={{ left: `${((active + 0.5) / buckets.length) * 100}%` }}>
          <b>{cur.label}{cur.detail ? ` · ${cur.detail}` : ''}</b>
          <span><i className="in" />{incomeLabel}
            <strong>{idr(cur.income)}</strong></span>
          <span><i className="out" />{expenseLabel}
            <strong>{idr(cur.expense)}</strong></span>
        </div>
      )}
      <div className="qw-chart-body">
        <div className="qw-yaxis" aria-hidden="true">
          <span>{axisLabel(max)}</span>
          <span>{axisLabel(max / 2)}</span>
          <span>0</span>
        </div>
        <div className="qw-plot-wrap" ref={wrapRef}>
          <div className="qw-gridlines" aria-hidden="true">
            <i /><i /><i /></div>
          <div className="qw-flowbars-plot">
            {buckets.map((b, i) => (
              <button key={b.label} type="button"
                className={`qw-flowbars-group${active === i ? ' on' : ''}`}
                aria-label={describe(b)}
                aria-expanded={active === i}
                aria-describedby={active === i ? tipId : undefined}
                onPointerEnter={(e) => {
                  if (e.pointerType === 'mouse') setActive(i)
                }}
                onPointerLeave={(e) => {
                  if (e.pointerType === 'mouse') setActive(null)
                }}
                onFocus={() => { focusAt.current = Date.now(); setActive(i) }}
                onBlur={() => setActive(null)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setActive(null)
                }}
                onClick={() => setActive(
                  active === i && Date.now() - focusAt.current > 400
                    ? null : i)}>
                <span aria-hidden="true" data-trend="in"
                  className="qw-bar qw-bar-in"
                  style={{ height: `${Math.max(2, (b.income / max) * 100)}%` }} />
                <span aria-hidden="true" data-trend="out"
                  className="qw-bar qw-bar-out"
                  style={{ height: `${Math.max(2, (b.expense / max) * 100)}%` }} />
              </button>
            ))}
          </div>
          <TrendOverlay geom={geom} active={active} lines={[
            { key: 'in', color: '#256B4E' },
            { key: 'out', color: '#B97F35' }]} />
        </div>
      </div>
      <div className="qw-flowbars-labels qw-xlabels" aria-hidden="true">
        {buckets.map((b, i) => (
          <span key={b.label}
            className={active === i ? 'on' : undefined}>{b.label}</span>
        ))}
      </div>
    </div>
  )
}


/** Single block/bar per cycle (Savings Rate) PLUS trendline
 *  overlay connecting the rate points (Alex 30 Dec 2026):
 *  tap/hover/focus tooltip shows exact dates + rate + net.
 *  No selected-column outline. */
export function RateBars({ buckets }: {
  buckets: { label: string; detail?: string; rate: number;
    net: number; income: number }[]
}) {
  const max = Math.max(10, ...buckets.map((b) => Math.abs(b.rate)))
  const [active, setActive] = useState<number | null>(null)
  const focusAt = useRef(0)
  const tipId = useId()
  const cur = active == null ? null : buckets[active]
  const describe = (b: typeof buckets[number]) =>
    `${b.label}${b.detail ? `, ${b.detail}` : ''}: savings rate ${Math.round(b.rate)}%, net ${idr(b.net)} of ${idr(b.income)} in`
  const { wrapRef, geom } = useBarTops(JSON.stringify(buckets))
  return (
    <div className="qw-flowbars" role="group"
      aria-label={buckets.map(describe).join('; ')}>
      {cur && active != null && (
        <div className="qw-flow-tip" role="tooltip" id={tipId}
          data-align={active === 0 ? 'start'
            : active === buckets.length - 1 ? 'end' : 'center'}
          style={{ left: `${((active + 0.5) / buckets.length) * 100}%` }}>
          <b>{cur.label}{cur.detail ? ` · ${cur.detail}` : ''}</b>
          <span><i className="in" />Savings rate
            <strong>{Math.round(cur.rate)}%</strong></span>
          <span><i className="out" />Net
            <strong>{idr(cur.net)}</strong></span>
        </div>)}
      <div className="qw-chart-body">
        <div className="qw-yaxis" aria-hidden="true">
          <span>{Math.round(max)}%</span>
          <span>{Math.round(max / 2)}%</span><span>0</span>
        </div>
        <div className="qw-plot-wrap" ref={wrapRef}>
          <div className="qw-gridlines" aria-hidden="true">
            <i /><i /><i /></div>
          <div className="qw-flowbars-plot">
            {buckets.map((b, i) => (
              <button key={b.label + i} type="button"
                className={`qw-flowbars-group${active === i ? ' on' : ''}`}
                aria-label={describe(b)} aria-expanded={active === i}
                aria-describedby={active === i ? tipId : undefined}
                onPointerEnter={(e) => {
                  if (e.pointerType === 'mouse') setActive(i) }}
                onPointerLeave={(e) => {
                  if (e.pointerType === 'mouse') setActive(null) }}
                onFocus={() => { focusAt.current = Date.now(); setActive(i) }}
                onBlur={() => setActive(null)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setActive(null) }}
                onClick={() => setActive(
                  active === i && Date.now() - focusAt.current > 400
                    ? null : i)}>
                <span aria-hidden="true" data-trend="rate"
                  className={`qw-bar ${b.rate >= 0 ? 'qw-bar-in' : 'qw-bar-out'}`}
                  style={{ height: `${Math.max(2, (Math.abs(b.rate) / max) * 100)}%`, width: 22, maxWidth: 22 }} />
              </button>))}
          </div>
          <TrendOverlay geom={geom} active={active} lines={[
            { key: 'rate', color: '#256B4E',
              dot: (i) => buckets[i].rate >= 0
                ? '#256B4E' : '#B97F35' }]} />
        </div>
      </div>
      <div className="qw-flowbars-labels qw-xlabels" aria-hidden="true">
        {buckets.map((b, i) => (
          <span key={b.label + i}
            className={active === i ? 'on' : undefined}>{b.label}</span>))}
      </div>
    </div>
  )
}

/** Editorial trend lines (reference Analytics): two series,
 *  jade vs amber, dots at points, soft area under first series. */
export function TrendLines({ series, labels, ariaLabel, axis = true }: {
  series: { name: string; color: string; values: number[] }[]
  labels: string[]; ariaLabel: string; axis?: boolean
}) {
  const W = 320; const H = 130; const PAD = 6
  const all = series.flatMap((x) => x.values)
  const max = niceCeil(Math.max(1, ...all))
  const pt = (v: number, i: number, n: number) => [
    PAD + (n <= 1 ? W / 2 : (i / (n - 1)) * (W - PAD * 2)),
    H - PAD - (v / max) * (H - PAD * 2),
  ] as const
  return (
    <div className="qw-trend">
      <div className="qw-chart-body">
        {axis && (<div className="qw-yaxis" aria-hidden="true">
          <span>{axisLabel(max)}</span>
          <span>{axisLabel(max * 2 / 3)}</span>
          <span>{axisLabel(max / 3)}</span>
          <span>0</span>
        </div>)}
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel}
          preserveAspectRatio="none">
          {[0, 1 / 3, 2 / 3, 1].map((f) => (
            <line key={`h${f}`} x1={PAD} x2={W - PAD}
              y1={PAD + f * (H - PAD * 2)} y2={PAD + f * (H - PAD * 2)}
              className="qw-trend-grid" />))}
          {[0, 0.25, 0.5, 0.75, 1].map((f) => (
            <line key={`v${f}`} x1={PAD + f * (W - PAD * 2)}
              x2={PAD + f * (W - PAD * 2)} y1={PAD} y2={H - PAD}
              className="qw-trend-grid" />))}
          {series.map((ser) => {
            const pts = ser.values.map((v, i) => pt(v, i, ser.values.length))
            const d = pts.map(([x, y], i) =>
              `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
            return (
              <g key={ser.name}>
                <path d={d} fill="none" stroke={ser.color} strokeWidth="2.6"
                  strokeLinejoin="round" strokeLinecap="round" />
                {pts.filter((_, i) => pts.length <= 12 || i % Math.ceil(pts.length / 8) === 0 || i === pts.length - 1)
                  .map(([x, y], i) => (
                    <circle key={i} cx={x} cy={y} r="3" fill={ser.color}
                      stroke="var(--v3-surface)" strokeWidth="1.4" />))}
              </g>
            )
          })}
        </svg>
      </div>
      <div className={`qw-flowbars-labels${axis ? ' qw-xlabels' : ''}`} aria-hidden="true">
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
