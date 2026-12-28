import { useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import type { BudgetHealth, CalendarTx, MiniAppSummary, RecurringOccurrence } from '../api'
import RecurringCard from '../RecurringCard'
import SetupChecklist from '../SetupChecklist'
import DebtHealth, { CcUtilization } from '../DebtHealth'
import { ReimbursementStrip } from '../Reimbursement'
import { computeSafeToSpend } from '../safeToSpend'
import { idr, money } from '../privacy'
import { Collapsible } from '../ui-shared'


function mom(cur: number, prev: number | undefined): string {
  if (prev === undefined) return ''
  if (prev === 0) return cur === 0 ? ' · MoM 0%' : ' · MoM new'
  const pct = ((cur - prev) / Math.abs(prev)) * 100
  return ` · MoM ${pct >= 0 ? '+' : ''}${pct.toFixed(0)}%`
}

type MonthlyView = 'cashflow' | 'position'

function MonthlyChart({ monthly, view }: {
  monthly: MiniAppSummary['monthly']; view: MonthlyView
}) {
  const [selected, setSelected] = useState<number | null>(null)
  const values = view === 'cashflow'
    ? monthly.flatMap((m) => [m.income, m.expense, Math.abs(m.surplus)])
    : monthly.flatMap((m) => [m.tracked_assets ?? 0, m.tracked_liabilities ?? 0,
        Math.abs(m.tracked_net_worth ?? 0)])
  const max = Math.max(1, ...values)
  const W = 320, H = 120, base = 96, group = W / Math.max(1, monthly.length)
  const bw = Math.min(16, group / 3)
  const sel = selected !== null ? monthly[selected] : null
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="tma-chart" role="img"
        aria-label={view === 'cashflow'
          ? 'Income versus expense, last 6 months'
          : 'Assets versus liabilities with net worth marker, last 6 months'}>
        <line x1="0" y1={base} x2={W} y2={base} stroke="currentColor" opacity=".25" />
        {monthly.map((m, i) => {
          const x = i * group + group / 2
          const a = view === 'cashflow' ? m.income : (m.tracked_assets ?? 0)
          const b = view === 'cashflow' ? m.expense : (m.tracked_liabilities ?? 0)
          const dot = view === 'cashflow' ? m.surplus : (m.tracked_net_worth ?? 0)
          const ah = (a / max) * 78, bh = (b / max) * 78
          const aLabel = view === 'cashflow' ? 'income' : 'assets'
          const bLabel = view === 'cashflow' ? 'expense' : 'liabilities'
          const dotLabel = view === 'cashflow' ? 'surplus' : 'net worth'
          return (
            <g key={m.label} onClick={() => setSelected(i)} style={{ cursor: 'pointer' }}>
              <rect x={x - group / 2} y={0} width={group} height={H} fill="transparent">
                <title>{m.label} {aLabel} {idr(a)}, {bLabel} {idr(b)}, {dotLabel} {idr(dot)}</title>
              </rect>
              <rect x={x - bw - 1} y={base - ah} width={bw} height={ah} rx="2" fill="#2e9e6b">
                <title>{m.label} {aLabel} {idr(a)}</title></rect>
              <rect x={x + 1} y={base - bh} width={bw} height={bh} rx="2"
                fill={view === 'cashflow' ? '#d9534f' : '#d98a1f'}>
                <title>{m.label} {bLabel} {idr(b)}</title></rect>
              <circle cx={x} cy={base - Math.max(-14, Math.min(84, (dot / max) * 78))}
                r="3" fill={dot < 0 ? '#d9534f' : '#f5c542'}
                stroke="rgba(0,0,0,.35)" strokeWidth=".6">
                <title>{m.label} {dotLabel} {idr(dot)}</title></circle>
              <text x={x} y={H - 4} textAnchor="middle" fontSize="9" fill="currentColor" opacity=".65">
                {m.label.slice(0, 3)}{m.is_partial ? '*' : ''}</text>
            </g>
          )
        })}
      </svg>
      <p className="tma-muted tma-hint">
        {view === 'cashflow'
          ? '🟢 Income · 🔴 Expense · 🟡 Surplus dot'
          : '🟢 Assets · 🟠 Liabilities · 🟡 Net worth dot (🔴 when negative)'}
        {monthly.some((m) => m.is_partial) ? ' · * month to date' : ''}
      </p>
      {sel && (
        <p className="tma-hint" aria-live="polite">
          <strong>{sel.label}{sel.is_partial ? ' (month to date)' : ''}:</strong>{' '}
          {view === 'cashflow'
            ? <>income {idr(sel.income)} · expense {idr(sel.expense)} · surplus {idr(sel.surplus)}</>
            : <>assets {idr(sel.tracked_assets ?? 0)} · liabilities {idr(sel.tracked_liabilities ?? 0)}
                {' '}· net worth {idr(sel.tracked_net_worth ?? 0)}
                {sel.debt_to_asset_ratio != null
                  ? ` · debt-to-asset ${(sel.debt_to_asset_ratio * 100).toFixed(0)}%` : ''}</>}
        </p>
      )}
    </div>
  )
}

function MonthlyCard({ monthly }: { monthly: MiniAppSummary['monthly'] }) {
  const [view, setView] = useState<MonthlyView>(() => {
    try {
      const raw = sessionStorage.getItem('pl-ui-monthly-view')
      return raw === 'cashflow' ? 'cashflow' : 'position'
    } catch { return 'position' }
  })
  const pick = (v: MonthlyView) => {
    setView(v)
    try { sessionStorage.setItem('pl-ui-monthly-view', v) } catch { /* private mode */ }
  }
  const empty = monthly.every((m) => !m.income && !m.expense
    && !(m.tracked_assets ?? 0) && !(m.tracked_liabilities ?? 0))
  const first = monthly[0]
  const last = monthly[monthly.length - 1]
  const nwChange = first && last
    ? (last.tracked_net_worth ?? 0) - (first.tracked_net_worth ?? 0) : 0
  return (
    <div>
      <div className="tma-seg" role="tablist" aria-label="Monthly view">
        <button role="tab" aria-selected={view === 'position'}
          className={view === 'position' ? 'on' : ''}
          onClick={() => pick('position')}>Assets vs Liabilities</button>
        <button role="tab" aria-selected={view === 'cashflow'}
          className={view === 'cashflow' ? 'on' : ''}
          onClick={() => pick('cashflow')}>Cash flow</button>
      </div>
      {empty ? (
        <p className="tma-muted tma-hint">📭 No data yet.</p>
      ) : (<>
        <MonthlyChart monthly={monthly} view={view} />
        {last && (
          <p className="tma-hint">
            Net worth {nwChange >= 0 ? 'up' : 'down'} <strong className={nwChange < 0 ? 'tma-neg' : 'tma-pos'}>
              {idr(Math.abs(nwChange))}</strong> over 6 months
            {last.debt_to_asset_ratio != null
              ? <> · debt-to-asset <strong>{(last.debt_to_asset_ratio * 100).toFixed(0)}%</strong></>
              : null}
          </p>
        )}
      </>)}
      {monthly.map((m, i) => {
        const prev = monthly[i - 1]
        return (
          <div className="tma-grid-block" key={m.label}>
            <div className="tma-grid-row">
              <span className="tma-name">{m.label}{m.is_partial ? ' *' : ''}
                <small className="tma-muted"> · 🟢 {idr(m.income)}{mom(m.income, prev?.income)}
                  {' '}· 🔴 {idr(m.expense)}{mom(m.expense, prev?.expense)}</small></span>
              <strong className={`tma-amt ${m.surplus < 0 ? 'tma-neg' : 'tma-pos'}`}>
                {idr(m.surplus)}<small className="tma-muted">{mom(m.surplus, prev?.surplus)}</small></strong>
            </div>
            <p className="tma-muted tma-hint tma-monthly-position">
              Assets {idr(m.tracked_assets ?? 0)} · Liabilities {idr(m.tracked_liabilities ?? 0)}
              {' '}· Net worth <strong className={(m.tracked_net_worth ?? 0) < 0 ? 'tma-neg' : 'tma-pos'}>
                {idr(m.tracked_net_worth ?? 0)}</strong>
              {m.net_worth_change != null && <> · Δ {idr(m.net_worth_change)}</>}
              {m.debt_to_asset_ratio != null
                && <> · debt-to-asset {(m.debt_to_asset_ratio * 100).toFixed(0)}%</>}
            </p>
          </div>
        )
      })}
    </div>
  )
}

// Home tab (G2 extraction from App.tsx). All state stays in App and
// arrives as props; MonthlyCard keeps its own view state as before.
export default function HomeScreen({ data, liabilities, initData, activeBudget,
  openCards, toggleCard, safeOpen, setSafeOpen, recurringAddSignal,
  recurringPrefill, allocationCard, goalsCard, onOpenReimburse,
  onOpenBudgetTab, onOpenBudgetSetup, onOpenAccounts, onOpenRecurring,
  onRecurringDone, onPayObligation, onAddTransaction, onEditTransaction,
  onAddOnDate }: {
  data: MiniAppSummary
  liabilities: MiniAppSummary['position']['liability_accounts']
  initData: string
  activeBudget: BudgetHealth | null
  openCards: Record<string, boolean>
  toggleCard: (key: string) => void
  safeOpen: boolean
  setSafeOpen: Dispatch<SetStateAction<boolean>>
  recurringAddSignal: number
  recurringPrefill: string | null
  allocationCard: ReactNode
  goalsCard: ReactNode
  onOpenReimburse: () => void
  onOpenBudgetTab: () => void
  onOpenBudgetSetup: (periodId: number | null, categoryId: number | null) => void
  onOpenAccounts: () => void
  onOpenRecurring: (prefill: string | null) => void
  onRecurringDone: () => void
  onPayObligation: (occ: RecurringOccurrence) => void
  onAddTransaction: () => void
  onEditTransaction: (tx: CalendarTx, date: string) => void
  onAddOnDate: (date: string) => void
}) {
  return (<>
<div className={`tma-hero${data.position.tracked_net_worth < 0 ? ' tma-hero-danger' : data.position.tracked_liabilities > 0 ? ' tma-hero-debt' : ''}`}>
  <p className="tma-hero-hi">Hi {data.user.first_name} 👋 · Available</p>
  <h1 className="tma-balance">{idr(data.position.available_balance)}</h1>
  <p className="tma-hero-line">
    🧭 Net worth <strong>{idr(data.position.tracked_net_worth)}</strong>
    {data.position.tracked_net_worth < 0 && data.position.tracked_liabilities > 0
      ? <span className="tma-hero-warn"> · ⚠️ debt &gt; assets</span>
      : data.position.tracked_net_worth < 0
        ? <span className="tma-hero-warn"> · ⚠️ negative asset account</span>
      : data.position.tracked_liabilities > 0
        ? <span className="tma-hero-debt-text"> · debt {idr(data.position.tracked_liabilities)}</span>
        : ' · debt-free 🎉'}
  </p>
  {data.position.asset_accounts.some((a) => a.reserved && a.currency !== 'USD') && (
    <p className="tma-hero-sub">🔒 {idr(data.position.asset_accounts
      .filter((a) => a.reserved && a.currency !== 'USD')
      .reduce((sum, a) => sum + a.balance_as_of, 0))} reserved</p>)}
  {data.position.asset_accounts.filter((a) => a.currency === 'USD' && a.active !== false).map((a) => (
    <p className="tma-hero-sub" key={a.account_id}>🇺🇸 {a.name} <strong>{money(a.balance_as_of, 'USD')}</strong>{data.position.fx_estimate ? <> ≈ <strong>{idr(data.position.fx_estimate.estimated_usd_idr)}</strong> est.</> : ' · separate, not converted'}</p>))}
  {data.position.fx_estimate && (<>
    <p className="tma-hero-sub">📊 Est. total assets <strong>{idr(data.position.fx_estimate.estimated_total_assets)}</strong> (IDR {idr(data.position.tracked_assets)} + US est.)</p>
    <p className="tma-hero-sub">📊 Est. net worth <strong>{idr(data.position.fx_estimate.estimated_net_worth)}</strong></p>
    <p className="tma-hero-sub">💱 USD/IDR {data.position.fx_estimate.rate.toLocaleString('id-ID')} · {data.position.fx_estimate.rate_date} · {data.position.fx_estimate.source}{data.position.fx_estimate.stale ? ' · ⚠️ stale' : ''}</p>
  </>)}
</div>

<ReimbursementStrip
  amount={data.reimbursement?.amount ?? 0}
  claimCount={data.reimbursement?.claim_count ?? 0}
  onOpen={onOpenReimburse} />

{(() => {
  const active = activeBudget
  const today = data.recurring?.today
    ?? new Date().toISOString().slice(0, 10)
  const safe = computeSafeToSpend(active, today)
  return (
    <div className="tma-card tma-safe">
      {safe.state === 'ok' || safe.state === 'over' ? (<>
        <button type="button" className="tma-safe-main"
          aria-expanded={safeOpen}
          onClick={() => setSafeOpen((v) => !v)}>
          <span className="tma-safe-label">
            🎯 Left today {safeOpen ? '▾' : '▸'}</span>
          <span className={`tma-safe-amount${safe.state === 'over' ? ' tma-safe-over' : ''}`}>
            {safe.state === 'over'
              ? `⚠️ over budget by ${idr(-safe.remaining)}`
              : idr(safe.daily)}
          </span>
        </button>
        {safe.filled < safe.total && (
          <p className="tma-muted tma-hint">
            {safe.filled}/{safe.total} ceilings set</p>)}
        {safeOpen && (
          <p className="tma-muted tma-hint tma-safe-math">
            {idr(safe.remaining)} left ÷ {safe.daysLeft} day
            {safe.daysLeft === 1 ? '' : 's'} incl. today · basis{' '}
            {idr(safe.basis)}
            {safe.overallCapped
              ? ' (overall limit caps ceilings)' : ''}
            {' '}· spent {idr(safe.expenseActual)} · allocation excluded
          </p>)}
      </>) : (<>
        <p className="tma-safe-label">🎯 Left today</p>
        <p className="tma-muted tma-hint">
          {safe.state === 'no-ceilings'
            ? 'Set ceilings to see daily safe-to-spend.'
            : 'No active period — set one up first.'}
        </p>
        <button type="button" className="tma-secondary tma-safe-cta"
          onClick={onOpenBudgetTab}>
          📊 Open Budget</button>
      </>)}
    </div>
  )
})()}

<SetupChecklist data={data}
  onOpenBudget={onOpenBudgetSetup}
  onOpenAccounts={onOpenAccounts}
  onOpenRecurring={onOpenRecurring} />

{data.recurring && (
  <RecurringCard recurring={data.recurring}
    openAddSignal={recurringAddSignal}
    prefillName={recurringPrefill}
    initData={initData} onDone={onRecurringDone}
    liabilities={liabilities}
    onPayObligation={onPayObligation}
    onAddTransaction={onAddTransaction}
    onEditTransaction={onEditTransaction}
    onAddOnDate={onAddOnDate} />
)}

<Collapsible title="🏦 Accounts" open={openCards.accounts}
  onToggle={() => toggleCard('accounts')}
  badge={`${data.position.asset_accounts.filter((a) => a.active !== false).length} accounts`}>
  {data.position.asset_accounts.filter((a) => a.active !== false).map((a) => (
    <div className="tma-grid-row" key={a.account_id}>
      <span className="tma-name">🏦 {a.name}
        <small className="tma-muted"> · {(a.subtype ?? 'ASSET').replaceAll('_', ' ')}{a.reserved ? ' · 🔒 reserved' : ''}</small>
        {a.description && <small className="tma-muted tma-account-description">{a.description}</small>}</span>
      <strong className={`tma-amt ${a.balance_as_of < 0 ? 'tma-neg' : ''}`}>{money(a.balance_as_of, a.currency)}</strong>
    </div>
  ))}
</Collapsible>

<Collapsible title="💳 Liabilities" open={openCards.liabilities}
  onToggle={() => toggleCard('liabilities')}
  badge={data.position.tracked_liabilities > 0 ? idr(data.position.tracked_liabilities) : 'clear 🎉'}>
  {(data.reimbursement?.amount ?? 0) > 0 && (
    <button type="button"
      className="tma-grid-row tma-row-btn"
      onClick={onOpenReimburse}
      aria-label="Buka daftar klaim reimburse istri">
      <span className="tma-name">🧾 Reimburse istri
        <small className="tma-muted"> · {data.reimbursement?.claim_count ?? 0} klaim · tap untuk bayar</small></span>
      <strong className="tma-amt tma-neg">
        debt {idr(data.reimbursement?.amount ?? 0)}</strong>
    </button>
  )}
  {liabilities.length === 0
    && (data.reimbursement?.amount ?? 0) === 0
    ? <p className="tma-muted tma-hint">No liabilities 🎉</p>
    : liabilities.map((l) => (
      <div key={l.account_id}>
        <div className="tma-grid-row tma-liability-row">
          <span className="tma-name">💳 {l.name}
            {l.subtype ? <small className="tma-muted tma-debt-detail">{({ CREDIT_CARD: 'Kartu kredit', LOAN: 'Pinjaman', PERSONAL_DEBT: 'Utang pribadi', PAYLATER: 'Paylater' } as Record<string, string>)[l.subtype] ?? l.subtype.replaceAll('_', ' ')}</small> : null}</span>
          <strong className={`tma-amt ${l.balance_as_of > 0 ? 'tma-neg' : 'tma-pos'}`}>
            {l.balance_as_of > 0 ? `utang ${idr(l.balance_as_of)}` : 'lunas ✅'}</strong>
        </div>
        <CcUtilization owed={l.balance_as_of} limit={l.credit_limit} />
      </div>
    ))}
  <DebtHealth data={data.debt_health} />
</Collapsible>

<Collapsible title="📅 Monthly" open={openCards.monthly}
  onToggle={() => toggleCard('monthly')}>
  <MonthlyCard monthly={data.monthly} />
</Collapsible>

{allocationCard}
{goalsCard}
  </>)
}
