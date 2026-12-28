import { useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import type { BudgetHealth, CalendarTx, MiniAppSummary, RecurringOccurrence } from '../api'
import RecurringCard from '../RecurringCard'
import SetupChecklist from '../SetupChecklist'
import DebtHealth, { CcUtilization } from '../DebtHealth'
import { ReimbursementStrip } from '../Reimbursement'
import { computeSafeToSpend } from '../safeToSpend'
import { idr, money } from '../privacy'
import { Bar, Button, Card, EmptyState, Pill, Row, Segmented } from '../components/primitives'
import BrandLogo from '../components/BrandLogo'

// Home tab on the new pl- component system (G4, 28 Dec 2026).
// Order above the fold: hero -> Left today -> next-due strip.
// State stays in App and arrives as props; MonthlyCard keeps its
// own view state as before. Child cards moved to pl- in G7.

function mom(cur: number, prev: number | undefined): string {
  if (prev === undefined) return ''
  if (prev === 0) return cur === 0 ? ' · MoM 0%' : ' · MoM new'
  const pct = ((cur - prev) / Math.abs(prev)) * 100
  return ` · MoM ${pct >= 0 ? '+' : ''}${pct.toFixed(0)}%`
}

const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

function PlCollapsible({ title, open, onToggle, badge, children }: {
  title: string; open: boolean; onToggle: () => void
  badge?: ReactNode; children: ReactNode
}) {
  return (
    <Card className="pl-home-card">
      <button type="button" className="pl-home-collapse-head"
        onClick={onToggle} aria-expanded={open}>
        <span className="pl-home-collapse-title">{title}</span>
        {badge}
        <span className="pl-home-collapse-action">
          {open ? 'Close ▾' : 'Open ▸'}</span>
      </button>
      {open && <div className="pl-home-collapse-body">{children}</div>}
    </Card>
  )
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
      <svg viewBox={`0 0 ${W} ${H}`} className="pl-home-chart" role="img"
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
              <rect x={x - bw - 1} y={base - ah} width={bw} height={ah} rx="2" fill="var(--chart-pos)">
                <title>{m.label} {aLabel} {idr(a)}</title></rect>
              <rect x={x + 1} y={base - bh} width={bw} height={bh} rx="2"
                fill={view === 'cashflow' ? 'var(--chart-neg)' : 'var(--chart-warn)'}>
                <title>{m.label} {bLabel} {idr(b)}</title></rect>
              <circle cx={x} cy={base - Math.max(-14, Math.min(84, (dot / max) * 78))}
                r="3" fill={dot < 0 ? 'var(--chart-neg)' : 'var(--chart-marker)'}
                stroke="rgba(0,0,0,.35)" strokeWidth=".6">
                <title>{m.label} {dotLabel} {idr(dot)}</title></circle>
              <text x={x} y={H - 4} textAnchor="middle" fontSize="9" fill="currentColor" opacity=".65">
                {m.label.slice(0, 3)}{m.is_partial ? '*' : ''}</text>
            </g>
          )
        })}
      </svg>
      <p className="pl-home-hint">
        {view === 'cashflow'
          ? '🟢 Income · 🔴 Expense · 🟡 Surplus dot'
          : '🟢 Assets · 🟠 Liabilities · 🟡 Net worth dot (🔴 when negative)'}
        {monthly.some((m) => m.is_partial) ? ' · * month to date' : ''}
      </p>
      {sel && (
        <p className="pl-home-hint pl-home-hint-strong" aria-live="polite">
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
  const [detailOpen, setDetailOpen] = useState(false)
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
      <Segmented ariaLabel="Monthly view" value={view} onChange={pick}
        options={[
          { id: 'position', label: 'Assets vs Liabilities' },
          { id: 'cashflow', label: 'Cash flow' },
        ]} />
      {empty ? (
        <EmptyState icon="📭" title="No data yet." hint="Monthly income, expense and position appear after transactions are recorded." />
      ) : (<>
        <MonthlyChart monthly={monthly} view={view} />
        {last && (
          <p className="pl-home-hint pl-home-hint-strong">
            Net worth {nwChange >= 0 ? 'up' : 'down'} <strong className={nwChange < 0 ? 'pl-neg' : 'pl-pos'}>
              {idr(Math.abs(nwChange))}</strong> over 6 months
            {last.debt_to_asset_ratio != null
              ? <> · debt-to-asset <strong>{(last.debt_to_asset_ratio * 100).toFixed(0)}%</strong></>
              : null}
          </p>
        )}
      </>)}
      <button type="button" className="pl-home-collapse-head"
        aria-expanded={detailOpen}
        onClick={() => setDetailOpen((v) => !v)}>
        <span className="pl-home-collapse-title">Month detail</span>
        <span className="pl-home-collapse-action">
          {detailOpen ? 'Close ▾' : 'Open ▸'}</span>
      </button>
      {detailOpen && monthly.map((m, i) => {
        const prev = monthly[i - 1]
        return (
          <div className="pl-home-month" key={m.label}>
            <Row
              label={<>{m.label}{m.is_partial ? ' *' : ''}</>}
              sub={<>🟢 {idr(m.income)}{mom(m.income, prev?.income)}
                {' '}· 🔴 {idr(m.expense)}{mom(m.expense, prev?.expense)}</>}
              value={<span className={m.surplus < 0 ? 'pl-neg' : 'pl-pos'}>
                {idr(m.surplus)}<small className="pl-home-sub">
                  {mom(m.surplus, prev?.surplus)}</small></span>} />
            <p className="pl-home-hint">
              Assets {idr(m.tracked_assets ?? 0)} · Liabilities {idr(m.tracked_liabilities ?? 0)}
              {' '}· Net worth <strong className={(m.tracked_net_worth ?? 0) < 0 ? 'pl-neg' : 'pl-pos'}>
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

export default function HomeScreen({ data, liabilities, initData, activeBudget,
  openCards, toggleCard, safeOpen, setSafeOpen, recurringAddSignal,
  recurringPrefill, allocationCard, goalsCard, onOpenReimburse,
  onOpenBudgetTab, onOpenBudgetSetup, onOpenAccounts, onOpenRecurring,
  onRecurringDone, onPayObligation, onAddTransaction, onEditTransaction,
  onAddOnDate, onOpenInsights }: {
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
  onOpenInsights?: () => void
}) {
  const pos = data.position
  const heroTone = pos.tracked_net_worth < 0 ? ' pl-home-hero-danger'
    : pos.tracked_liabilities > 0 ? ' pl-home-hero-debt' : ''
  const today = data.recurring?.today
    ?? new Date().toISOString().slice(0, 10)
  const safe = computeSafeToSpend(activeBudget, today)
  // Same due-safety derivation RecurringCard used (overdue first,
  // else nearest unpaid); strip now sits above the fold and the
  // card below hides its duplicate via hideDueStrip.
  const dueSafety = data.recurring?.overdue?.[0]
    ?? data.recurring?.global_next_due
    ?? data.recurring?.views?.calendar?.overdue?.[0]
    ?? data.recurring?.views?.calendar?.global_next_due
    ?? null
  return (<>
<section className={`pl-home-hero${heroTone}`}>
  <p className="pl-home-hero-hi">Hi {data.user.first_name} 👋</p>
  <span className="pl-home-hero-label">Available balance</span>
  <h1 className="pl-home-balance">{idr(pos.available_balance)}</h1>
  {pos.tracked_net_worth < 0 && (
    <p className="pl-home-hero-line"><span className="pl-home-hero-warn">
      ⚠️ {pos.tracked_liabilities > 0 ? 'debt > assets' : 'negative asset account'}
    </span></p>)}
  <div className="pl-dash-foot pl-home-hero-foot">
    <span>Net worth <strong>{idr(pos.tracked_net_worth)}</strong></span>
    <span className="is-right">{pos.tracked_liabilities > 0
      ? <>Debt <strong>{idr(pos.tracked_liabilities)}</strong></>
      : <>Debt <strong>clear</strong></>}</span>
  </div>
  {pos.asset_accounts.some((a) => a.reserved && a.currency !== 'USD') && (
    <p className="pl-home-hero-sub">🔒 {idr(pos.asset_accounts
      .filter((a) => a.reserved && a.currency !== 'USD')
      .reduce((sum, a) => sum + a.balance_as_of, 0))} reserved</p>)}
  {pos.asset_accounts.filter((a) => a.currency === 'USD' && a.active !== false).map((a) => (
    <p className="pl-home-hero-sub" key={a.account_id}>🇺🇸 {a.name} <strong>{money(a.balance_as_of, 'USD')}</strong>{pos.fx_estimate ? <> ≈ <strong>{idr(pos.fx_estimate.estimated_usd_idr)}</strong> est.</> : ' · separate, not converted'}</p>))}
  {pos.fx_estimate && (<>
    <p className="pl-home-hero-sub">📊 Est. total assets <strong>{idr(pos.fx_estimate.estimated_total_assets)}</strong> (IDR {idr(pos.tracked_assets)} + US est.)</p>
    <p className="pl-home-hero-sub">📊 Est. net worth <strong>{idr(pos.fx_estimate.estimated_net_worth)}</strong></p>
    <p className="pl-home-hero-sub">💱 USD/IDR {pos.fx_estimate.rate.toLocaleString('id-ID')} · {pos.fx_estimate.rate_date} · {pos.fx_estimate.source}{pos.fx_estimate.stale ? ' · ⚠️ stale' : ''}</p>
  </>)}
</section>

<Card className="pl-home-card pl-home-safe pl-dash-tint-mint">
  {safe.state === 'ok' || safe.state === 'over' ? (<>
    <button type="button" className="pl-home-safe-main"
      aria-expanded={safeOpen}
      onClick={() => setSafeOpen((v) => !v)}>
      <span className="pl-dash-head">
        <span className="pl-dash-title">Left today <small>· per day {safeOpen ? '▾' : '▸'}</small></span>
        <Pill tone={safe.state === 'over' ? 'neg' : 'pos'}>
          {safe.state === 'over' ? '⚠️ Over basis' : `● ${safe.daysLeft} day${safe.daysLeft === 1 ? '' : 's'} left`}
        </Pill>
      </span>
      <span className={`pl-dash-huge${safe.state === 'over' ? ' pl-neg' : ''}`}>
        {safe.state === 'over'
          ? `over by ${idr(-safe.remaining)}`
          : idr(safe.daily)}
      </span>
      <span className="pl-home-safe-sub">
        {safe.state === 'over'
          ? 'Budget period already over its basis'
          : 'Safe to spend per day, incl. today'}</span>
    </button>
    <div className="pl-dash-progress">
      <Bar value={safe.expenseActual} max={safe.basis}
        over={safe.state === 'over'}
        label="Budget spent this period" />
      <span className="pl-dash-pct">
        {safe.basis > 0 ? `${Math.round((safe.expenseActual / safe.basis) * 100)}%` : '—'}
      </span>
    </div>
    <div className="pl-dash-foot">
      <span>Spent <strong>{idr(safe.expenseActual)}</strong></span>
      <span className="is-right">Remaining <strong>{idr(safe.remaining)}</strong></span>
    </div>
    {safe.filled < safe.total && (
      <p className="pl-home-hint">
        {safe.filled}/{safe.total} ceilings set</p>)}
    {safeOpen && (
      <p className="pl-home-hint">
        {idr(safe.remaining)} left ÷ {safe.daysLeft} day
        {safe.daysLeft === 1 ? '' : 's'} incl. today · basis{' '}
        {idr(safe.basis)}
        {safe.overallCapped
          ? ' (overall limit caps ceilings)' : ''}
        {' '}· spent {idr(safe.expenseActual)} · allocation excluded
      </p>)}
  </>) : (<>
    <p className="pl-dash-title">Left today <small>· per day</small></p>
    <p className="pl-home-hint">
      {safe.state === 'no-ceilings'
        ? 'Set ceilings to see daily safe-to-spend.'
        : 'No active period — set one up first.'}
    </p>
    <Button variant="secondary" onClick={onOpenBudgetTab}>
      📊 Open Budget</Button>
  </>)}
</Card>

{dueSafety && (
  <button type="button"
    className={`pl-home-due${dueSafety.overdue ? ' pl-home-due-overdue' : ''}`}
    aria-label={`Pay ${dueSafety.name} ${idr(dueSafety.remaining_amount)} due ${fmtDay(dueSafety.date)}`}
    onClick={() => onPayObligation(dueSafety)}>
    <BrandLogo name={dueSafety.name} size={32} decorative />
    <span className="pl-home-due-main">
      {dueSafety.overdue ? '🚨 Overdue' : '⏰ Next due'}{' '}
      <strong>{fmtDay(dueSafety.date)}</strong>
      {' · '}{dueSafety.name}
      {dueSafety.overdue ? ` · ${dueSafety.days_late}d late` : ''}
      {dueSafety.payment_status === 'partial' ? ' · partial' : ''}
    </span>
    <strong className="pl-neg">{idr(dueSafety.remaining_amount)}</strong>
    <span aria-hidden="true">Pay ›</span>
  </button>
)}

<ReimbursementStrip
  amount={data.reimbursement?.amount ?? 0}
  claimCount={data.reimbursement?.claim_count ?? 0}
  onOpen={onOpenReimburse} />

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
    hideDueStrip
    onPayObligation={onPayObligation}
    onAddTransaction={onAddTransaction}
/>
)}

<PlCollapsible title="🏦 Accounts" open={openCards.accounts}
  onToggle={() => toggleCard('accounts')}
  badge={<Pill tone="accent">
    {pos.asset_accounts.filter((a) => a.active !== false).length} accounts</Pill>}>
  {pos.asset_accounts.filter((a) => a.active !== false).map((a) => (
    <Row key={a.account_id}
      leading={<BrandLogo name={a.name} description={a.description} size={36} decorative />}
      label={a.name}
      sub={<>{(a.subtype ?? 'ASSET').replaceAll('_', ' ')}
        {a.reserved ? ' · 🔒 reserved' : ''}
        {a.description && <span className="pl-home-desc">{a.description}</span>}</>}
      value={<span className={a.balance_as_of < 0 ? 'pl-neg' : undefined}>
        {money(a.balance_as_of, a.currency)}</span>} />
  ))}
</PlCollapsible>

<PlCollapsible title="💳 Liabilities" open={openCards.liabilities}
  onToggle={() => toggleCard('liabilities')}
  badge={<Pill tone={pos.tracked_liabilities > 0 ? 'neg' : 'pos'}>
    {pos.tracked_liabilities > 0 ? idr(pos.tracked_liabilities) : 'clear 🎉'}</Pill>}>
  {(data.reimbursement?.amount ?? 0) > 0 && (
    <Row onClick={onOpenReimburse}
      ariaLabel="Open wife reimbursement claim list"
      leading={<BrandLogo name="Wife reimbursement" size={36} decorative />}
      label="🧾 Wife reimbursement"
      sub={<>{data.reimbursement?.claim_count ?? 0} claim{(data.reimbursement?.claim_count ?? 0) === 1 ? '' : 's'} · tap to pay</>}
      value={<span className="pl-neg">
        debt {idr(data.reimbursement?.amount ?? 0)}</span>} />
  )}
  {liabilities.length === 0
    && (data.reimbursement?.amount ?? 0) === 0
    ? <EmptyState icon="🎉" title="No liabilities" />
    : liabilities.map((l) => (
      <div key={l.account_id}>
        <Row
          leading={<BrandLogo name={l.name} description={l.description} size={36} decorative />}
          label={l.name}
          sub={l.subtype
            ? ({ CREDIT_CARD: 'Credit card', LOAN: 'Loan', PERSONAL_DEBT: 'Personal debt', PAYLATER: 'Paylater' } as Record<string, string>)[l.subtype] ?? l.subtype.replaceAll('_', ' ')
            : undefined}
          value={<span className={l.balance_as_of > 0 ? 'pl-neg' : 'pl-pos'}>
            {l.balance_as_of > 0 ? `debt ${idr(l.balance_as_of)}` : 'paid off ✅'}</span>} />
        <CcUtilization owed={l.balance_as_of} limit={l.credit_limit} />
      </div>
    ))}
  <DebtHealth data={data.debt_health} />
</PlCollapsible>

<PlCollapsible title="📅 Monthly" open={openCards.monthly}
  onToggle={() => toggleCard('monthly')}
  badge={data.monthly.length > 0 ? <Pill tone={data.monthly[data.monthly.length - 1].surplus < 0 ? 'neg' : 'pos'}>{data.monthly[data.monthly.length - 1].label.slice(0, 3)} surplus {idr(data.monthly[data.monthly.length - 1].surplus)}</Pill> : undefined}>
  <MonthlyCard monthly={data.monthly} />
</PlCollapsible>

{onOpenInsights && (
  <Card className="pl-home-card">
    <Button variant="secondary" className="pl-btn-full"
      onClick={onOpenInsights}>
      📊 Insights — cash flow, spending, budget &amp; savings charts ›
    </Button>
  </Card>
)}

{allocationCard}
{goalsCard}
  </>)
}
