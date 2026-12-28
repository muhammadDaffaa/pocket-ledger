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
    <div className="tma-cc-util">
      <div className="tma-bar" role="progressbar" aria-valuenow={Math.min(100, pct)}
        aria-valuemin={0} aria-valuemax={100}
        aria-label={`Utilisasi limit ${pctLabel}%`}>
        <div className={tone === 'ok' ? '' : 'over'}
          style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
      <small className="tma-muted">
        {pctLabel}% terpakai · sisa limit {idr(available)} dari {idr(limit)}
        {' '}· berdasarkan tercatat
      </small>
    </div>
  )
}

// Whole-debt composition + remaining per liability (Alex, 28 Dec
// 2026). Bars only where a recorded basis exists; otherwise the
// remaining balance alone. Numbers from backend, zero-token.
const SEGMENT_COLORS = ['#2e7d5b', '#d98a1f', '#4a6fa5', '#9b5de5',
  '#d9534f', '#5b8e7d', '#bc6c25', '#6c757d']

const fmtPct = (pct: number) => pct.toFixed(1).replace('.', ',')

function DebtItemRow({ item, color }: { item: DebtItem; color: string }) {
  const barPct = item.utilization_pct ?? item.remaining_pct
  const inst = item.installment
  return (
    <div className="tma-debt-item">
      <div className="tma-grid-row">
        <span className="tma-name">
          <span className="tma-debt-dot" style={{ background: color }} />
          {item.name}
          {item.share_pct != null && (
            <small className="tma-muted"> · {fmtPct(item.share_pct)}% utang</small>
          )}
        </span>
        <strong className="tma-amt">sisa {idr(item.owed)}</strong>
      </div>
      {barPct != null && (
        <div className="tma-bar tma-bar-mini" role="progressbar"
          aria-valuenow={Math.min(100, barPct)} aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`Sisa ${item.name} ${fmtPct(barPct)}%`}>
          <div style={{ width: `${Math.min(100, barPct)}%`,
            background: color }} />
        </div>
      )}
      <small className="tma-muted">
        {item.utilization_pct != null && item.credit_limit
          ? `${fmtPct(item.utilization_pct)}% terpakai · sisa limit `
            + `${idr(item.available_limit ?? 0)} dari ${idr(item.credit_limit)}`
          : item.remaining_pct != null && item.recorded_principal
            ? `sisa ${fmtPct(item.remaining_pct)}% dari tercatat awal `
              + `${idr(item.recorded_principal)} · sudah bayar `
              + `${idr(item.paid_recorded ?? 0)}`
            : 'berdasarkan tercatat'}
        {inst && ` · sisa ${inst.remaining_count}x cicilan `
          + `${idr(inst.amount)}`
          + (inst.window_total
            ? ` dari ${inst.window_total} cicilan tercatat` : '')
          + (inst.next_due ? ` · berikutnya ${inst.next_due}` : '')}
      </small>
    </div>
  )
}

export function DebtComposition({ items }: { items?: DebtItem[] }) {
  const rows = (items ?? []).filter(i => i.owed > 0)
  if (!rows.length) return null
  return (
    <div className="tma-debt-composition">
      <div className="tma-debt-stack" role="img"
        aria-label="Komposisi total utang">
        {rows.map((item, i) => (
          <div key={`${item.account_id ?? item.name}`}
            style={{ width: `${item.share_pct ?? 0}%`,
              background: SEGMENT_COLORS[i % SEGMENT_COLORS.length] }}
            title={`${item.name} ${item.share_pct ?? 0}%`} />
        ))}
      </div>
      {rows.map((item, i) => (
        <DebtItemRow key={`${item.account_id ?? item.name}`} item={item}
          color={SEGMENT_COLORS[i % SEGMENT_COLORS.length]} />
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
    <div className="tma-debt-health">
      <div className="tma-grid-row">
        <span className="tma-name">🏥 Debt vs income
          <small className="tma-muted"> · total utang {idr(data.total_debt)}
            {' '}(CC {idr(data.cc_owed)} + lain {idr(data.other_debt)}
            {' '}+ reimburse istri {idr(data.wife_reimburse_owed ?? 0)})</small>
        </span>
      </div>
      <DebtComposition items={data.debt_items} />
      {data.monthly_income ? (<>
        <div className="tma-grid-row">
          <span className="tma-name">Cicilan/bulan {idr(data.monthly_debt_service)}
            <small className="tma-muted"> · tetap {idr(data.fixed_debt_service)}
              {' '}+ CC {idr(data.cc_debt_service)}
              {data.cc_service_basis === 'estimate_10pct'
                ? ' (estimasi minimum 10% dari owed, asumsi)'
                : data.cc_service_basis === 'recurring'
                  ? ' (tagihan recurring tercatat)' : ''}</small>
          </span>
          <strong className="tma-amt">
            {dsr?.toFixed(1).replace('.', ',')}% gaji
            {data.dsr_status ? ` ${DSR_LABEL[data.dsr_status]}` : ''}
          </strong>
        </div>
        <div className="tma-grid-row">
          <span className="tma-name">Total utang vs gaji
            <small className="tma-muted"> · gaji cycle {idr(data.monthly_income)}
              {data.income_period ? ` (${data.income_period})` : ''}
              {data.income_is_current_cycle ? '' : ' · cycle terakhir ada income'}</small>
          </span>
          <strong className="tma-amt">
            {mult?.toFixed(1).replace('.', ',')}x
            {data.multiple_status ? ` ${MULT_LABEL[data.multiple_status]}` : ''}
          </strong>
        </div>
        <p className="tma-muted tma-hint">
          Threshold usulan: cicilan &lt;30% sehat, 30–40% waspada, &gt;40% berat;
          total utang ≤6x ringan, 6–12x sedang, &gt;12x berat.
          Berdasarkan tercatat, termasuk reimburse istri outstanding
          di total utang; cicilan/bulan tidak memasukkannya
          (tidak ada recurring obligation).
        </p>
      </>) : (
        <p className="tma-muted tma-hint">
          Income cycle belum tercatat — rasio belum bisa dihitung.
        </p>
      )}
    </div>
  )
}
