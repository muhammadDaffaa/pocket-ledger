import { idr } from './privacy'
import type { DebtHealthData, DebtItem } from './api'

// CC utilization + debt-vs-income (Alex, 28 Dec 2026). Display only:
// all numbers come from the deterministic backend, zero-token.
export function utilizationTone(pct: number): 'ok' | 'warn' | 'bad' {
  return pct >= 90 ? 'bad' : pct >= 70 ? 'warn' : 'ok'
}

export function CcUtilization({ owed, limit }: {
  owed: number; limit?: number | null
}) {
  if (!limit) return null
  const pct = Math.round((Math.max(0, owed) * 1000) / limit) / 10
  const available = limit - Math.max(0, owed)
  const tone = utilizationTone(pct)
  const pctLabel = pct.toFixed(1).replace('.', ',')
  return (
    <div className="pl-cc-util">
      <div className="pl-bar" role="progressbar" aria-valuenow={Math.min(100, pct)}
        aria-valuemin={0} aria-valuemax={100}
        aria-label={`Utilisasi limit ${pctLabel}%`}>
        <div className={tone === 'ok' ? 'pl-cc-ok' : tone === 'warn' ? 'over' : 'pl-cc-bad'}
          style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
      <small className="pl-muted pl-debt-detail">
        {pctLabel}% limit terpakai · sisa {idr(available)} dari {idr(limit)}
      </small>
    </div>
  )
}

// Whole-debt composition + remaining per liability (Alex, 28 Dec
// 2026). Colour by debt type so the stacked bar reads at a glance in
// light and dark; CC bar still turns amber >=70% / red >=90%.
// Bars only where a recorded basis exists. Zero-token display.
const TYPE_COLORS: Record<string, string> = {
  LOAN: 'var(--debt-loan)',
  CREDIT_CARD: 'var(--debt-credit-card)',
  PERSONAL_DEBT: 'var(--debt-personal)',
  PAYLATER: 'var(--debt-paylater)',
  WIFE_REIMBURSE: 'var(--debt-wife)',
}
const FALLBACK_COLORS = ['var(--debt-fallback-1)', 'var(--debt-fallback-2)',
  'var(--debt-fallback-3)', 'var(--debt-fallback-4)']

export function debtColor(item: DebtItem, index: number): string {
  return TYPE_COLORS[item.subtype?.toUpperCase()]
    ?? FALLBACK_COLORS[index % FALLBACK_COLORS.length]
}

function itemBarColor(item: DebtItem, color: string): string {
  if (item.utilization_pct != null) {
    const tone = utilizationTone(item.utilization_pct)
    if (tone === 'bad') return 'var(--debt-tone-bad)'
    if (tone === 'warn') return 'var(--debt-tone-warn)'
  }
  return color
}

const fmtPct = (pct: number) => pct.toFixed(1).replace('.', ',')

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul',
  'Agu', 'Sep', 'Okt', 'Nov', 'Des']
function fmtDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return m >= 1 && m <= 12 ? `${d} ${MONTHS[m - 1]} ${y}` : iso
}

function DebtItemRow({ item, color }: { item: DebtItem; color: string }) {
  const barPct = item.utilization_pct ?? item.remaining_pct
  const inst = item.installment
  return (
    <div className="pl-debt-item">
      <div className="pl-grid-row">
        <span className="pl-name">
          <span className="pl-debt-dot" style={{ background: color }} />
          {item.name}
          {item.share_pct != null && (
            <small className="pl-muted"> · {fmtPct(item.share_pct)}% total</small>
          )}
        </span>
        <strong className="pl-amt">sisa {idr(item.owed)}</strong>
      </div>
      {barPct != null && (
        <div className="pl-bar pl-bar-mini" role="progressbar"
          aria-valuenow={Math.min(100, barPct)} aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`Sisa ${item.name} ${fmtPct(barPct)}%`}>
          <div style={{ width: `${Math.min(100, barPct)}%`,
            background: itemBarColor(item, color) }} />
        </div>
      )}
      <small className="pl-muted pl-debt-detail">
        {item.utilization_pct != null && item.credit_limit
          ? `${fmtPct(item.utilization_pct)}% limit terpakai · sisa limit `
            + `${idr(item.available_limit ?? 0)} dari ${idr(item.credit_limit)}`
          : item.remaining_pct != null && item.recorded_principal
            ? `sisa ${fmtPct(item.remaining_pct)}% dari awal tercatat `
              + `${idr(item.recorded_principal)} · terbayar `
              + `${idr(item.paid_recorded ?? 0)}`
            : 'berdasarkan tercatat'}
        {inst && (
          <span className="pl-debt-detail">
            sisa {inst.remaining_count}× cicilan {idr(inst.amount)}
            {inst.window_total
              ? ` dari ${inst.window_total} tercatat` : ''}
            {inst.next_due ? ` · berikut ${fmtDate(inst.next_due)}` : ''}
          </span>
        )}
      </small>
    </div>
  )
}

export function DebtComposition({ items }: { items?: DebtItem[] }) {
  const rows = (items ?? []).filter(i => i.owed > 0)
  if (!rows.length) return null
  return (
    <div className="pl-debt-composition">
      <div className="pl-debt-stack" role="img"
        aria-label="Komposisi total utang">
        {rows.map((item, i) => (
          <div key={`${item.account_id ?? item.name}`}
            style={{ width: `${item.share_pct ?? 0}%`,
              background: debtColor(item, i) }}
            title={`${item.name} ${item.share_pct ?? 0}%`} />
        ))}
      </div>
      {rows.map((item, i) => (
        <DebtItemRow key={`${item.account_id ?? item.name}`} item={item}
          color={debtColor(item, i)} />
      ))}
    </div>
  )
}

const DSR_LABEL: Record<string, string> = {
  healthy: '🟢 sehat', watch: '🟡 waspada', heavy: '🔴 berat',
}
const MULT_LABEL: Record<string, string> = {
  light: '🟢 ringan', moderate: '🟡 sedang', heavy: '🔴 berat',
}

export default function DebtHealth({ data }: { data?: DebtHealthData | null }) {
  if (!data || data.total_debt <= 0) return null
  const dsr = data.debt_service_ratio_pct
  const mult = data.total_debt_income_multiple
  return (
    <div className="pl-debt-health">
      <div className="pl-debt-head">
        <strong>🏥 Utang vs gaji</strong>
        <small className="pl-muted pl-debt-detail">
          total utang {idr(data.total_debt)} · CC {idr(data.cc_owed)}
          {' '}· lain {idr(data.other_debt)}
          {' '}· reimburse istri {idr(data.wife_reimburse_owed ?? 0)}
        </small>
      </div>
      <DebtComposition items={data.debt_items} />
      {data.monthly_income ? (<>
        <div className="pl-grid-row pl-debt-metric">
          <span className="pl-name">Cicilan / bulan
            <small className="pl-muted pl-debt-detail">
              tetap {idr(data.fixed_debt_service)}
              {' '}+ CC {idr(data.cc_debt_service)}
              {data.cc_service_basis === 'estimate_10pct'
                ? ' (est. minimum 10% owed)'
                : data.cc_service_basis === 'recurring'
                  ? ' (tagihan recurring)' : ''}
            </small>
          </span>
          <strong className="pl-amt">
            {idr(data.monthly_debt_service)}
            <small className="pl-debt-detail">
              {dsr?.toFixed(1).replace('.', ',')}% gaji
              {data.dsr_status ? ` · ${DSR_LABEL[data.dsr_status]}` : ''}
            </small>
          </strong>
        </div>
        <div className="pl-grid-row pl-debt-metric">
          <span className="pl-name">Total utang / gaji
            <small className="pl-muted pl-debt-detail">
              gaji {idr(data.monthly_income)}
              {data.income_period ? ` · ${data.income_period}` : ''}
              {data.income_is_current_cycle
                ? '' : ' · cycle terakhir ada income'}
            </small>
          </span>
          <strong className="pl-amt">
            {mult?.toFixed(1).replace('.', ',')}×
            {data.multiple_status
              ? <small className="pl-debt-detail">
                  {MULT_LABEL[data.multiple_status]}</small> : null}
          </strong>
        </div>
        <p className="pl-muted pl-hint">
          Patokan: cicilan &lt;30% sehat · 30–40% waspada · &gt;40% berat.
          Total ≤6× ringan · 6–12× sedang · &gt;12× berat.
          Angka tercatat; reimburse istri masuk total, tidak masuk cicilan.
        </p>
      </>) : (
        <p className="pl-muted pl-hint">
          Gaji cycle belum tercatat — rasio belum bisa dihitung.
        </p>
      )}
    </div>
  )
}
