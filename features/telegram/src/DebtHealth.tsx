import { idr } from './privacy'
import type { DebtHealthData } from './api'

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
