// Wallet v3 (Phase 5 part A, 30 Dec 2026): mockup v3 = spec.
// Wallet tab = balance-sheet summary: net worth, debt per account
// (zero balances hidden), grouped accounts (usable / locked /
// investment / USD separate), savings goals, this cycle's
// allocation, then Journey + Settings entries. CRUD stays in the
// existing Settings component, opened as a subview so no feature
// is lost during the rebuild. Figures come from the API summary
// only; USD is never mixed into IDR totals (no FX estimate).
import { lazy, Suspense, useState, type ReactNode } from 'react'
import type { MiniAppSummary } from '../api'
import { idr, isMasked, money } from '../privacy'
import { Icon, type IconName } from '../components/icons'
import { loadUiState, saveUiState } from '../ui-shared'
import './dompet-v3.css'

// Existing Settings (account/category/goal CRUD) code-split as
// before; App still prefetches its chunk when idle.

// English compact IDR for this screen (the shared beranda helper
// still renders Indonesian jt/rb suffixes).
const compactIdr = (n: number): string => {
  if (isMasked()) return idr(n)
  const abs = Math.abs(n); const sign = n < 0 ? '−' : ''
  if (abs >= 1_000_000) {
    return `${sign}Rp${(abs / 1_000_000).toLocaleString('en-GB',
      { maximumFractionDigits: 1 })}M`
  }
  if (abs >= 1_000) return `${sign}Rp${Math.round(abs / 1_000)}K`
  return idr(n)
}
const Settings = lazy(() => import('../Settings'))

type Account = MiniAppSummary['position']['asset_accounts'][number]
type Liability = MiniAppSummary['position']['liability_accounts'][number]

// Mirrors backend NON_LIQUID_SUBTYPES (app/services/liquidity.py):
// investment/deposit instrument subtypes = Investment group, even
// when also locked for a goal.
const INVESTMENT_SUBTYPES = new Set([
  'SAVINGS_FUND', 'INVESTMENT', 'BROKERAGE', 'STOCK', 'STOCKS',
  'MUTUAL_FUND', 'RDPU', 'ETF', 'BOND', 'DEPOSIT', 'TIME_DEPOSIT',
  'FIXED_DEPOSIT',
])

const SUBTYPE_LABEL: Record<string, string> = {
  BANK: 'Bank', E_WALLET: 'E-wallet', CASH: 'Cash',
  SAVINGS: 'Savings', CREDIT_CARD: 'Credit card',
  INSTALLMENT: 'Installment', LOAN: 'Loan', INVESTMENT: 'Investment',
  STOCK: 'Stocks', STOCKS: 'Stocks', BROKERAGE: 'Brokerage',
  MUTUAL_FUND: 'Mutual fund', RDPU: 'Money market fund',
  ETF: 'ETF', BOND: 'Bond', DEPOSIT: 'Deposit',
  TIME_DEPOSIT: 'Time deposit', FIXED_DEPOSIT: 'Fixed deposit',
  SAVINGS_FUND: 'Savings fund',
}
const subtypeLabel = (s?: string) =>
  SUBTYPE_LABEL[(s ?? '').toUpperCase()]
  ?? (s ? s.replaceAll('_', ' ').toLowerCase() : 'Account')

export type AccountGroup = {
  id: 'usable' | 'locked' | 'investment' | 'usd'
  title: string; rows: Account[]; total: number
}

/** Active account groups: USD always separate (never in IDR
 *  totals), then investment, then locked (reserved), rest usable. */
export function groupAccounts(accounts: Account[]): AccountGroup[] {
  const active = accounts.filter((a) => a.active !== false)
  const groups: AccountGroup[] = [
    { id: 'usable', title: 'Usable', rows: [], total: 0 },
    { id: 'locked', title: 'Locked', rows: [], total: 0 },
    { id: 'investment', title: 'Investment', rows: [], total: 0 },
    { id: 'usd', title: 'USD (separate)', rows: [], total: 0 },
  ]
  for (const a of active) {
    const g = a.currency === 'USD' ? groups[3]
      : INVESTMENT_SUBTYPES.has((a.subtype ?? '').toUpperCase())
        ? groups[2]
        : a.reserved ? groups[1] : groups[0]
    g.rows.push(a)
    g.total += a.balance_as_of
  }
  return groups.filter((g) => g.rows.length > 0)
}

export type DebtRow = {
  key: string; name: string; owed: number; sub?: string
  paidPct: number | null; creditLimit: number | null
  utilizationPct: number | null
}

const fmtDay = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-GB',
      { day: 'numeric', month: 'short', timeZone: 'UTC' })
}

/** Remaining debt per account; zero/paid-off rows hidden.
 *  Prefers debt_health (installments + limits), falls back to
 *  liability accounts from position. */
export function debtRows(data: MiniAppSummary): DebtRow[] {
  const items = (data.debt_health?.debt_items ?? [])
    .filter((d) => d.owed > 0)
  if (items.length > 0) {
    return items.map((d) => {
      const inst = d.installment
      const paidPct = inst?.paid_count != null && inst.total_count
        ? (inst.paid_count / inst.total_count) * 100
        : d.remaining_pct != null ? 100 - d.remaining_pct : null
      const sub = inst?.paid_count != null && inst.total_count
        ? `${inst.paid_count} of ${inst.total_count} installments`
          + (inst.next_due ? ` · next ${fmtDay(inst.next_due)}` : '')
        : subtypeLabel(d.subtype)
      return {
        key: String(d.account_id ?? d.name), name: d.name,
        owed: d.owed, sub, paidPct,
        creditLimit: d.credit_limit,
        utilizationPct: d.utilization_pct,
      }
    })
  }
  return (data.position.liability_accounts ?? [])
    .filter((l: Liability) => l.active !== false && l.balance_as_of > 0)
    .map((l) => ({
      key: String(l.account_id), name: l.name,
      owed: l.balance_as_of, sub: subtypeLabel(l.subtype),
      paidPct: null, creditLimit: l.credit_limit ?? null,
      utilizationPct: l.utilization_pct ?? null,
    }))
}

const pct = (v: number, max: number) =>
  max > 0 ? Math.min(100, Math.max(0, (v / max) * 100)) : 0
const pctLabel = (v: number, max: number) => {
  const p = max > 0 ? (v / max) * 100 : 0
  return `${p > 0 && p < 1 ? p.toFixed(1)
    : Math.round(p)}%`
}

function Bar({ value, max, tone }: {
  value: number; max: number; tone: 'g' | 'n' | 'a' | 'w'
}) {
  return (
    <div className="v3-track" aria-hidden="true">
      <i className={`v3-fill v3-fill-${tone}`}
        style={{ width: `${pct(value, max)}%` }} />
    </div>
  )
}

function Row({ label, sub, right, tone }: {
  label: string; sub?: string; right: string; tone?: string
}) {
  return (
    <div className="v3-row">
      <span className="v3-row-main"><span>{label}</span>
        {sub && <small>{sub}</small>}</span>
      <b className={tone}>{right}</b>
    </div>
  )
}

function Section({ id, icon, title, summary, open, onToggle, children }: {
  id: string; icon: IconName; title: string; summary: string; open: boolean
  onToggle: () => void; children: ReactNode
}) {
  return (
    <section className="v3-card" aria-label={title}>
      <button type="button" className="v3-dompet-head"
        aria-expanded={open} aria-controls={`v3-dompet-${id}`}
        onClick={onToggle}>
        <span className="v3-row-main">
          <span className="v3-dompet-title v3-head-ic"><Icon name={icon} size={16} /> {title}</span>
          <small>{summary}</small>
        </span>
        <span className={`v3-dompet-chevron${open ? ' open' : ''}`}
          aria-hidden="true">
          <Icon name="chevronDown" size={20} />
        </span>
      </button>
      {open && <div id={`v3-dompet-${id}`}
        className="v3-dompet-body">{children}</div>}
    </section>
  )
}

function Entry({ icon, title, sub, onClick }: {
  icon: IconName; title: string; sub: string; onClick: () => void
}) {
  return (
    <button type="button" className="v3-row v3-row-btn v3-dompet-entry"
      onClick={onClick}>
      <span className="v3-dompet-entry-icon" aria-hidden="true">
        <Icon name={icon} size={20} />
      </span>
      <span className="v3-row-main"><span>{title}</span>
        <small>{sub}</small></span>
      <Icon name="chevronRight" size={20} />
    </button>
  )
}

export default function DompetV3({ data, initData, onDone,
  onOpenJourney }: {
  data: MiniAppSummary
  initData: string
  onDone: () => void
  /** Journey entry (dividend page); wired by App.
   *  Without the callback, the Journey entry is not shown. */
  onOpenJourney?: () => void
}) {
  const [view, setView] = useState<'wallet' | 'settings'>('wallet')
  const [open, setOpen] = useState<Record<string, boolean>>(() =>
    loadUiState('dompet-v3', {
      debt: true, accounts: true, goals: true, allocation: true,
    }))
  const toggle = (k: string) => setOpen((s) => {
    const next = { ...s, [k]: !s[k] }
    saveUiState('dompet-v3', next)
    return next
  })

  const pos = data.position
  const debts = debtRows(data)
  const debtTotal = debts.reduce((s, d) => s + d.owed, 0)
  const dsr = data.debt_health?.debt_service_ratio_pct
  const groups = groupAccounts(pos.asset_accounts)
  const goals = data.goals ?? []
  const goalSaved = goals.reduce(
    (s, g) => s + (g.current_saved ?? g.current_amount ?? 0), 0)
  const goalTarget = goals.reduce(
    (s, g) => s + (g.target_amount ?? 0), 0)
  const alloc = (data.budget?.parents ?? []).filter(
    (p) => p.tx_type === 'ALLOCATION')
  const allocActual = alloc.reduce(
    (s, p) => s + (p.allocation_actual ?? p.actual), 0)
  const allocCeiling = alloc.reduce((s, p) => s + p.ceiling, 0)

  if (view === 'settings') {
    return (
      <div className="v3-dompet">
        <button type="button" className="v3-row v3-row-btn"
          onClick={() => setView('wallet')}>
          <span className="v3-row-main"><span>‹ Back to Accounts</span></span>
        </button>
        <h1 className="v3-halo">Settings</h1>
        <div className="v3-dompet-settings">
          <Suspense fallback={(
            <div className="pl-state" role="status" aria-busy="true">
              Loading settings…</div>
          )}>
            <Settings initData={initData}
              accounts={pos.asset_accounts}
              liabilities={(pos.liability_accounts ?? [])
                .filter((l) => l.active !== false)}
              goals={goals} onDone={onDone} />
          </Suspense>
        </div>
      </div>
    )
  }

  return (
    <div className="v3-dompet">
      <h1 className="v3-halo">Accounts</h1>

      <section className="v3-card v3-hero" aria-label="Net worth">
        <small className="v3-head-ic"><Icon name="chart" size={16} /> Net worth</small>
        <div className="v3-big">{idr(pos.tracked_net_worth)}</div>
        <small>Assets {compactIdr(pos.tracked_assets)} minus debt{' '}
          {compactIdr(pos.tracked_liabilities)} · available{' '}
          {compactIdr(pos.available_balance)}</small>
      </section>

      <Section id="debt" icon="landmark" title="Debt"
        summary={debts.length > 0
          ? `${debts.length} account${debts.length === 1 ? '' : 's'} · ${idr(debtTotal)} remaining`
          : 'No debt recorded'}
        open={open.debt ?? true} onToggle={() => toggle('debt')}>
        {debts.length === 0
          ? <p className="v3-note">No debt remaining. All paid off.</p>
          : debts.map((d) => (
            <div key={d.key}>
              <Row label={d.name} sub={d.sub} right={idr(d.owed)}
                tone="v3-neg" />
              {d.paidPct != null && (
                <>
                  <Bar value={d.paidPct} max={100} tone="g" />
                  <small>{Math.round(d.paidPct)}% paid off</small>
                </>
              )}
              {d.creditLimit != null && d.utilizationPct != null && (
                <>
                  <Row label="Limit used"
                    right={`${Math.round(d.utilizationPct)}%`} />
                  <Bar value={d.owed} max={d.creditLimit} tone="w" />
                </>
              )}
            </div>
          ))}
        {dsr != null && debts.length > 0 && (
          <Row label="Debt payments share of income"
            right={`${Math.round(dsr)}%`} />)}
      </Section>

      <Section id="accounts" icon="wallet" title="Accounts"
        summary={groups.length > 0
          ? groups.map((g) => `${g.title} ${g.id === 'usd'
            ? money(g.total, 'USD') : compactIdr(g.total)}`).join(' · ')
          : 'No accounts yet'}
        open={open.accounts ?? true} onToggle={() => toggle('accounts')}>
        {groups.length === 0
          ? <p className="v3-note">
            No accounts yet. Add one in Settings.</p>
          : groups.map((g) => (
            <div key={g.id} className="v3-dompet-group">
              <div className="v3-row v3-dompet-group-head">
                <span className="v3-row-main">
                  <span>{g.id === 'locked' && (
                    <Icon name="lock" size={14} />)} {g.title}</span>
                </span>
                <b>{g.id === 'usd'
                  ? money(g.total, 'USD') : idr(g.total)}</b>
              </div>
              {g.rows.map((a) => (
                <Row key={a.account_id} label={a.name}
                  sub={[subtypeLabel(a.subtype),
                    a.reserved && g.id !== 'locked'
                      ? 'locked for a goal' : null,
                    a.description || null]
                    .filter(Boolean).join(' · ')}
                  right={money(a.balance_as_of, a.currency)}
                  tone={a.balance_as_of < 0 ? 'v3-neg' : undefined} />
              ))}
            </div>
          ))}
      </Section>

      <Section id="goals" icon="piggy" title="Savings goals"
        summary={goals.length > 0
          ? `${compactIdr(goalSaved)} saved`
            + (goalTarget > 0 ? ` of ${compactIdr(goalTarget)}` : '')
          : 'No goals yet'}
        open={open.goals ?? true} onToggle={() => toggle('goals')}>
        {goals.length === 0
          ? <p className="v3-note">
            No savings goals yet. Create one in Settings.</p>
          : goals.map((g) => {
            const saved = g.current_saved ?? g.current_amount ?? 0
            const target = g.target_amount ?? 0
            const linked = (g.linked_accounts ?? [])
              .map((a) => a.name).join(', ') || g.account_name
            return (
              <div key={g.id}>
                <Row label={g.name}
                  sub={[target > 0
                    ? `${compactIdr(saved)} / ${compactIdr(target)}`
                    : 'Target not set',
                    linked || null,
                    g.target_date
                      ? `by ${fmtDay(g.target_date)}` : null]
                    .filter(Boolean).join(' · ')}
                  right={target > 0
                    ? pctLabel(saved, target) : compactIdr(saved)} />
                {target > 0 && <Bar value={saved} max={target} tone="a" />}
              </div>
            )
          })}
      </Section>

      <Section id="allocation" icon="pie" title="Allocation this cycle"
        summary={alloc.length > 0
          ? `${compactIdr(allocActual)} allocated`
            + (allocCeiling > 0
              ? ` of ${compactIdr(allocCeiling)}` : '')
          : 'No allocation yet'}
        open={open.allocation ?? true} onToggle={() => toggle('allocation')}>
        {alloc.length === 0
          ? <p className="v3-note">No allocation categories this cycle.</p>
          : alloc.map((p) => {
            const actual = p.allocation_actual ?? p.actual
            return (
              <div key={p.id}>
                <Row label={p.name}
                  sub={p.ceiling > 0
                    ? `${compactIdr(actual)} / ${compactIdr(p.ceiling)}`
                    : 'No allocation target set'}
                  right={p.ceiling > 0
                    ? pctLabel(actual, p.ceiling) : compactIdr(actual)} />
                {p.ceiling > 0 && (
                  <Bar value={actual} max={p.ceiling} tone="a" />)}
                {(p.children ?? []).map((c) => (
                  <div key={c.id} className="v3-dompet-sub">
                    <Row label={c.name}
                      sub={c.allocated > 0
                        ? `${compactIdr(c.actual)} / ${compactIdr(c.allocated)}`
                        : undefined}
                      right={c.allocated > 0
                        ? pctLabel(c.actual, c.allocated)
                        : compactIdr(c.actual)} />
                  </div>
                ))}
              </div>
            )
          })}
      </Section>

      <section className="v3-card" aria-label="Accounts menu">
        {onOpenJourney && (
          <Entry icon="sprout" title="Perjalanan"
            sub="Dividends and your investment journey"
            onClick={onOpenJourney} />)}
        <Entry icon="gear" title="Settings"
          sub="Accounts, categories, goals, and more"
          onClick={() => setView('settings')} />
      </section>
    </div>
  )
}
