import { idr } from './privacy'
import type { DebtHealthData, DebtItem } from './api'
import { Pill } from './components/primitives'
import { SummaryStrip } from './StackedChart'

// CC utilization + debt-vs-income (Alex, 28 Dec 2026; chart/debt
// upgrade same day). Display only: all numbers come from the
// deterministic backend, zero-token. Payoff projection is a
// labelled ESTIMATE derived from recorded balance / installment
// only — interest rate is not recorded, so it is excluded and
// said so; never invented.
export function utilizationTone(pct: number): 'ok' | 'warn' | 'bad' {
  return pct >= 90 ? 'bad' : pct >= 70 ? 'warn' : 'ok'
}

const fmtPct = (pct: number) => pct.toFixed(1).replace('.', ',')

export function CcUtilization({ owed, limit }: {
  owed: number; limit?: number | null
}) {
  if (!limit) return null
  const pct = Math.round((Math.max(0, owed) * 1000) / limit) / 10
  const available = limit - Math.max(0, owed)
  const tone = utilizationTone(pct)
  const pctLabel = fmtPct(pct)
  return (
    <div className="pl-cc-util">
      <div className="pl-cc-head">
        <span className="pl-cc-head-label">Credit limit used</span>
        <span className="pl-cc-pct">{pctLabel}%</span>
      </div>
      <div className="pl-bar" role="progressbar" aria-valuenow={Math.min(100, pct)}
        aria-valuemin={0} aria-valuemax={100}
        aria-label={`Limit utilization ${pctLabel}%`}>
        <div className={tone === 'ok' ? 'pl-cc-ok' : tone === 'warn' ? 'over' : 'pl-cc-bad'}
          style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
      <div className="pl-cc-foot">
        <span>Remaining <strong>{idr(available)}</strong></span>
        <span className="is-right">Limit <strong>{idr(limit)}</strong></span>
      </div>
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

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul',
  'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
function fmtDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return m >= 1 && m <= 12 ? `${d} ${MONTHS[m - 1]} ${y}` : iso
}

/** ESTIMATE payoff month: next due + (remaining - 1) monthly
 *  installments. Derived only from recorded balance/installment;
 *  excludes interest/fees because no rate is recorded. */
export function payoffEstimate(item: DebtItem): string | null {
  const inst = item.installment
  if (!inst || inst.amount <= 0 || inst.remaining_count <= 0) return null
  const months = Math.ceil(item.owed / inst.amount)
  let when = ''
  if (inst.next_due) {
    const [y, m] = inst.next_due.split('-').map(Number)
    if (y && m >= 1 && m <= 12) {
      const idx = y * 12 + (m - 1) + (months - 1)
      when = ` · payoff ~${MONTHS[idx % 12]} ${Math.floor(idx / 12)}`
    }
  }
  return `ESTIMATE${when} if ${idr(inst.amount)}/month continues `
    + `(${months}× ${idr(inst.amount)} vs ${idr(item.owed)} owed); `
    + 'excludes interest/fees — rate not recorded'
}

function DebtItemRow({ item, color }: { item: DebtItem; color: string }) {
  const barPct = item.utilization_pct ?? item.remaining_pct
  const inst = item.installment
  const name = item.subtype?.toUpperCase() === 'WIFE_REIMBURSE'
    ? 'Wife reimbursement' : item.name
  const estimate = payoffEstimate(item)
  return (
    <div className="pl-debt-item">
      <div className="pl-grid-row">
        <span className="pl-name" title={name}>
          <span className="pl-debt-dot" style={{ background: color }} />
          <span className="pl-debt-name-text">{name}</span>
        </span>
        <strong className="pl-amt">{idr(item.owed)} left</strong>
      </div>
      {barPct != null && (
        <div className="pl-bar pl-bar-mini" role="progressbar"
          aria-valuenow={Math.min(100, barPct)} aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`${name} remaining ${fmtPct(barPct)}%`}>
          <div style={{ width: `${Math.min(100, barPct)}%`,
            background: itemBarColor(item, color) }} />
        </div>
      )}
      <small className="pl-muted pl-debt-detail">
        {item.share_pct != null
          ? `${fmtPct(item.share_pct)}% of total debt · ` : ''}
        {item.utilization_pct != null && item.credit_limit
          ? `${fmtPct(item.utilization_pct)}% of limit used · limit left `
            + `${idr(item.available_limit ?? 0)} of ${idr(item.credit_limit)}`
          : item.remaining_pct != null && item.recorded_principal
            ? `${fmtPct(item.remaining_pct)}% left of recorded starting `
              + `${idr(item.recorded_principal)} · paid `
              + `${idr(item.paid_recorded ?? 0)}`
            : 'based on recorded data'}
        {inst && (
          <span className="pl-debt-detail">
            {inst.remaining_count} installments of {idr(inst.amount)} left
            {inst.window_total
              ? ` of ${inst.window_total} recorded` : ''}
            {inst.next_due ? ` · next ${fmtDate(inst.next_due)}` : ''}
          </span>
        )}
        {estimate && (
          <span className="pl-debt-detail">{estimate}</span>
        )}
      </small>
    </div>
  )
}

export function DebtComposition({ items }: { items?: DebtItem[] }) {
  const rows = (items ?? []).filter(i => i.owed > 0)
  if (!rows.length) return null
  const total = rows.reduce((a, i) => a + i.owed, 0)
  return (
    <div className="pl-debt-composition">
      <div className="pl-debt-stack" role="img"
        aria-label={`Total debt composition, ${idr(total)}: ${rows.map((i) => `${i.name} ${idr(i.owed)}`).join(', ')}`}>
        {rows.map((item, i) => (
          <div key={`${item.account_id ?? item.name}`}
            style={{ width: `${item.share_pct ?? (total > 0 ? (item.owed / total) * 100 : 0)}%`,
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
  healthy: '🟢 healthy', watch: '🟡 watch', heavy: '🔴 heavy',
}
const MULT_LABEL: Record<string, string> = {
  light: '🟢 light', moderate: '🟡 moderate', heavy: '🔴 heavy',
}

/** DSR bar on a fixed 0–50% scale with the existing healthy
 *  threshold (<30%) and watch limit (40%) as markers. Values
 *  above 50% fill the bar and keep their exact % as text. */
function DsrBar({ pct, status }: { pct: number; status: string | null }) {
  const scale = 50
  const fill = Math.min(100, (Math.max(0, pct) / scale) * 100)
  return (
    <div className="pl-dsr">
      <div className="pl-dsr-track" role="progressbar"
        aria-valuenow={Math.min(100, pct)} aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`Debt service ratio ${fmtPct(pct)}% of salary${status ? `, ${status}` : ''}. Healthy below 30%, watch up to 40%.`}>
        <div className={`pl-dsr-fill${pct > 40 ? ' is-heavy' : ''}`}
          style={{ width: `${fill}%` }} />
        <span className="pl-dsr-marker" aria-hidden="true"
          style={{ left: `${(30 / scale) * 100}%` }} />
        <span className="pl-dsr-marker" aria-hidden="true"
          style={{ left: `${(40 / scale) * 100}%`, opacity: 0.45 }} />
      </div>
      <div className="pl-dsr-labels" aria-hidden="true">
        <span>0%</span>
        <span className="is-marker">▲ 30% healthy limit</span>
        <span>50%+</span>
      </div>
    </div>
  )
}

export default function DebtHealth({ data }: { data?: DebtHealthData | null }) {
  if (!data || data.total_debt <= 0) return null
  const dsr = data.debt_service_ratio_pct
  const mult = data.total_debt_income_multiple
  return (
    <div className="pl-debt-health">
      <div className="pl-debt-head">
        <strong>🏥 Debt vs salary</strong>
        <SummaryStrip label="Debt summary" items={[
          <>Total <strong>{idr(data.total_debt)}</strong></>,
          <>CC <strong>{idr(data.cc_owed)}</strong></>,
          <>Other <strong>{idr(data.other_debt)}</strong></>,
          <>Wife reimbursement{' '}
            <strong>{idr(data.wife_reimburse_owed ?? 0)}</strong></>,
        ]} />
      </div>
      <div className="pl-dash-stats pl-debt-stats"
        aria-label="Debt health metrics">
        <section className="pl-dash-stat">
          <p className="pl-dash-stat-label">Installments / month</p>
          <strong className="pl-dash-stat-value">
            {idr(data.monthly_debt_service)}</strong>
          {dsr != null
            ? <Pill tone={data.dsr_status === 'healthy' ? 'pos'
                : data.dsr_status === 'watch' ? 'warn' : 'neg'}>
                {fmtPct(dsr)}% of salary
                {data.dsr_status ? ` · ${DSR_LABEL[data.dsr_status]}` : ''}
              </Pill>
            : <p className="pl-dash-stat-sub">Salary not recorded yet</p>}
        </section>
        <section className="pl-dash-stat">
          <p className="pl-dash-stat-label">Total debt / salary</p>
          <strong className="pl-dash-stat-value">
            {mult != null ? `${fmtPct(mult)}×` : 'MISSING'}</strong>
          {data.multiple_status
            ? <Pill tone={data.multiple_status === 'light' ? 'pos'
                : data.multiple_status === 'moderate' ? 'warn' : 'neg'}>
                {MULT_LABEL[data.multiple_status]}</Pill>
            : <p className="pl-dash-stat-sub">Needs recorded salary</p>}
        </section>
      </div>
      <DebtComposition items={data.debt_items} />
      {data.monthly_income ? (<>
        {dsr != null && <DsrBar pct={dsr} status={data.dsr_status} />}
        <small className="pl-muted pl-debt-detail">
          Installments: fixed {idr(data.fixed_debt_service)}
          {' '}+ CC {idr(data.cc_debt_service)}
          {data.cc_service_basis === 'estimate_10pct'
            ? ' (est. minimum 10% owed)'
            : data.cc_service_basis === 'recurring'
              ? ' (recurring bill)' : ''}
          {' · '}salary {idr(data.monthly_income)}
          {data.income_period ? ` · ${data.income_period}` : ''}
          {data.income_is_current_cycle
            ? '' : ' · last cycle with income'}
        </small>
        <p className="pl-muted pl-hint">
          Guide: installments &lt;30% healthy · 30–40% watch · &gt;40% heavy.
          Total ≤6× light · 6–12× moderate · &gt;12× heavy.
          Recorded figures; wife reimbursement counts in the total, not in installments.
        </p>
      </>) : (
        <p className="pl-muted pl-hint">
          Cycle salary not recorded yet — ratios cannot be calculated yet.
        </p>
      )}
    </div>
  )
}
