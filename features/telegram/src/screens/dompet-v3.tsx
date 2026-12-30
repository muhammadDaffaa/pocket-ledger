// Dompet v3 (Fase 5 part A, 30 Dec 2026): mockup v3 = spec.
// Tab Dompet = neraca ringkas: kekayaan bersih, utang per akun
// (sisa nol disembunyikan), akun berkelompok bisa dipakai /
// terkunci / investasi / USD terpisah, target tabungan, alokasi
// siklus ini, lalu pintu Journey + Pengaturan. CRUD tetap di
// komponen Settings lama, dibuka sebagai subview supaya tidak ada
// fitur yang hilang selama rebuild. Angka dari API summary saja;
// USD tidak pernah dicampur ke total IDR (tanpa estimasi FX).
import { lazy, Suspense, useState, type ReactNode } from 'react'
import type { MiniAppSummary } from '../api'
import { idr, money } from '../privacy'
import { Icon, type IconName } from '../components/icons'
import { loadUiState, saveUiState } from '../ui-shared'
import { compactIdr } from './beranda-v3'
import './dompet-v3.css'

// Settings lama (CRUD akun/kategori/target) code-split seperti
// sebelumnya; App tetap prefetch chunk-nya saat idle.
const Settings = lazy(() => import('../Settings'))

type Account = MiniAppSummary['position']['asset_accounts'][number]
type Liability = MiniAppSummary['position']['liability_accounts'][number]

// Selaras NON_LIQUID_SUBTYPES backend (app/services/liquidity.py):
// subtype instrumen investasi/deposito = grup Investasi, walau
// juga terkunci untuk target.
const INVESTMENT_SUBTYPES = new Set([
  'SAVINGS_FUND', 'INVESTMENT', 'BROKERAGE', 'STOCK', 'STOCKS',
  'MUTUAL_FUND', 'RDPU', 'ETF', 'BOND', 'DEPOSIT', 'TIME_DEPOSIT',
  'FIXED_DEPOSIT',
])

const SUBTYPE_LABEL: Record<string, string> = {
  BANK: 'Bank', E_WALLET: 'E-wallet', CASH: 'Tunai',
  SAVINGS: 'Tabungan', CREDIT_CARD: 'Kartu kredit',
  INSTALLMENT: 'Cicilan', LOAN: 'Pinjaman', INVESTMENT: 'Investasi',
  STOCK: 'Saham', STOCKS: 'Saham', BROKERAGE: 'Sekuritas',
  MUTUAL_FUND: 'Reksa dana', RDPU: 'Reksa dana pasar uang',
  ETF: 'ETF', BOND: 'Obligasi', DEPOSIT: 'Deposito',
  TIME_DEPOSIT: 'Deposito', FIXED_DEPOSIT: 'Deposito',
  SAVINGS_FUND: 'Dana tabungan',
}
const subtypeLabel = (s?: string) =>
  SUBTYPE_LABEL[(s ?? '').toUpperCase()]
  ?? (s ? s.replaceAll('_', ' ').toLowerCase() : 'Akun')

export type AccountGroup = {
  id: 'usable' | 'locked' | 'investment' | 'usd'
  title: string; rows: Account[]; total: number
}

/** Grup akun aktif: USD selalu terpisah (tidak masuk total IDR),
 *  lalu investasi, lalu terkunci (reserved), sisanya bisa dipakai. */
export function groupAccounts(accounts: Account[]): AccountGroup[] {
  const active = accounts.filter((a) => a.active !== false)
  const groups: AccountGroup[] = [
    { id: 'usable', title: 'Bisa dipakai', rows: [], total: 0 },
    { id: 'locked', title: 'Terkunci', rows: [], total: 0 },
    { id: 'investment', title: 'Investasi', rows: [], total: 0 },
    { id: 'usd', title: 'USD (terpisah)', rows: [], total: 0 },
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
    : d.toLocaleDateString('id-ID',
      { day: 'numeric', month: 'short', timeZone: 'UTC' })
}

/** Sisa utang per akun; yang sudah nol/lunas disembunyikan.
 *  Utamakan debt_health (ada cicilan + limit), fallback akun
 *  liabilitas dari position. */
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
        ? `${inst.paid_count} dari ${inst.total_count} cicilan`
          + (inst.next_due ? ` · berikut ${fmtDay(inst.next_due)}` : '')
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
  return `${p > 0 && p < 1 ? p.toFixed(1).replace('.', ',')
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

function Section({ id, title, summary, open, onToggle, children }: {
  id: string; title: string; summary: string; open: boolean
  onToggle: () => void; children: ReactNode
}) {
  return (
    <section className="v3-card" aria-label={title}>
      <button type="button" className="v3-dompet-head"
        aria-expanded={open} aria-controls={`v3-dompet-${id}`}
        onClick={onToggle}>
        <span className="v3-row-main">
          <span className="v3-dompet-title">{title}</span>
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
  /** Pintu Journey (halaman dividend); App yang me-wire.
   *  Tanpa callback, entry Journey tidak ditampilkan. */
  onOpenJourney?: () => void
}) {
  const [view, setView] = useState<'dompet' | 'pengaturan'>('dompet')
  const [open, setOpen] = useState<Record<string, boolean>>(() =>
    loadUiState('dompet-v3', {
      utang: true, akun: true, target: true, alokasi: true,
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

  if (view === 'pengaturan') {
    return (
      <div className="v3-dompet">
        <button type="button" className="v3-row v3-row-btn"
          onClick={() => setView('dompet')}>
          <span className="v3-row-main"><span>‹ Kembali ke Dompet</span></span>
        </button>
        <h1 className="v3-halo">Pengaturan</h1>
        <div className="v3-dompet-settings">
          <Suspense fallback={(
            <div className="pl-state" role="status" aria-busy="true">
              Memuat pengaturan…</div>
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
      <h1 className="v3-halo">Dompet</h1>

      <section className="v3-card v3-hero" aria-label="Kekayaan bersih">
        <small>Kekayaan bersih</small>
        <div className="v3-big">{idr(pos.tracked_net_worth)}</div>
        <small>Aset {compactIdr(pos.tracked_assets)} dikurangi utang{' '}
          {compactIdr(pos.tracked_liabilities)} · tersedia{' '}
          {compactIdr(pos.available_balance)}</small>
      </section>

      <Section id="utang" title="Utang"
        summary={debts.length > 0
          ? `${debts.length} akun · sisa ${idr(debtTotal)}`
          : 'Tidak ada utang tercatat'}
        open={open.utang ?? true} onToggle={() => toggle('utang')}>
        {debts.length === 0
          ? <p className="v3-note">Tidak ada sisa utang. Semua lunas.</p>
          : debts.map((d) => (
            <div key={d.key}>
              <Row label={d.name} sub={d.sub} right={idr(d.owed)}
                tone="v3-neg" />
              {d.paidPct != null && (
                <>
                  <Bar value={d.paidPct} max={100} tone="g" />
                  <small>Lunas {Math.round(d.paidPct)}%</small>
                </>
              )}
              {d.creditLimit != null && d.utilizationPct != null && (
                <>
                  <Row label="Limit terpakai"
                    right={`${Math.round(d.utilizationPct)}%`} />
                  <Bar value={d.owed} max={d.creditLimit} tone="w" />
                </>
              )}
            </div>
          ))}
        {dsr != null && debts.length > 0 && (
          <Row label="Porsi cicilan dari pemasukan"
            right={`${Math.round(dsr)}%`} />)}
      </Section>

      <Section id="akun" title="Akun"
        summary={groups.length > 0
          ? groups.map((g) => `${g.title} ${g.id === 'usd'
            ? money(g.total, 'USD') : compactIdr(g.total)}`).join(' · ')
          : 'Belum ada akun'}
        open={open.akun ?? true} onToggle={() => toggle('akun')}>
        {groups.length === 0
          ? <p className="v3-note">
            Belum ada akun. Tambah lewat Pengaturan.</p>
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
                      ? 'terkunci untuk target' : null,
                    a.description || null]
                    .filter(Boolean).join(' · ')}
                  right={money(a.balance_as_of, a.currency)}
                  tone={a.balance_as_of < 0 ? 'v3-neg' : undefined} />
              ))}
            </div>
          ))}
      </Section>

      <Section id="target" title="Target tabungan"
        summary={goals.length > 0
          ? `${compactIdr(goalSaved)} terkumpul`
            + (goalTarget > 0 ? ` dari ${compactIdr(goalTarget)}` : '')
          : 'Belum ada target'}
        open={open.target ?? true} onToggle={() => toggle('target')}>
        {goals.length === 0
          ? <p className="v3-note">
            Belum ada target tabungan. Buat lewat Pengaturan.</p>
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
                    : 'Target belum diatur',
                    linked || null,
                    g.target_date
                      ? `sampai ${fmtDay(g.target_date)}` : null]
                    .filter(Boolean).join(' · ')}
                  right={target > 0
                    ? pctLabel(saved, target) : compactIdr(saved)} />
                {target > 0 && <Bar value={saved} max={target} tone="a" />}
              </div>
            )
          })}
      </Section>

      <Section id="alokasi" title="Alokasi siklus ini"
        summary={alloc.length > 0
          ? `${compactIdr(allocActual)} teralokasi`
            + (allocCeiling > 0
              ? ` dari ${compactIdr(allocCeiling)}` : '')
          : 'Belum ada alokasi'}
        open={open.alokasi ?? true} onToggle={() => toggle('alokasi')}>
        {alloc.length === 0
          ? <p className="v3-note">Belum ada kategori alokasi siklus ini.</p>
          : alloc.map((p) => {
            const actual = p.allocation_actual ?? p.actual
            return (
              <div key={p.id}>
                <Row label={p.name}
                  sub={p.ceiling > 0
                    ? `${compactIdr(actual)} / ${compactIdr(p.ceiling)}`
                    : 'Belum ada target alokasi'}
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

      <section className="v3-card" aria-label="Menu dompet">
        {onOpenJourney && (
          <Entry icon="sprout" title="Journey"
            sub="Dividen dan perjalanan investasi"
            onClick={onOpenJourney} />)}
        <Entry icon="sliders" title="Pengaturan"
          sub="Akun, kategori, target, dan lainnya"
          onClick={() => setView('pengaturan')} />
      </section>
    </div>
  )
}
