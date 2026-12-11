import { useEffect, useState } from 'react'
import { deleteTransaction, getMiniAppSummary, setBudgetCeiling, type MiniAppSummary } from './api'
import { getTelegramWebApp } from './telegram'
import AddForm, { type EditInitial } from './AddForm'
import Settings from './Settings'

const idr = (n: number) =>
  (n < 0 ? '-Rp' : 'Rp') + Math.abs(n).toLocaleString('id-ID')

export default function App() {
  const [data, setData] = useState<MiniAppSummary | null>(null)
  const [error, setError] = useState('')
  const [showAdd, setShowAdd] = useState(false)
  const [edit, setEdit] = useState<{ id: number; initial: EditInitial } | null>(null)
  const [initData, setInitData] = useState('')
  const [ceilingEdit, setCeilingEdit] = useState<{ id: number; value: string } | null>(null)
  const [ceilingMsg, setCeilingMsg] = useState('')

  useEffect(() => {
    const webApp = getTelegramWebApp()
    if (webApp) {
      webApp.ready()
      webApp.expand()
      document.documentElement.dataset.theme = webApp.colorScheme
      const t = webApp.themeParams
      if (t.bg_color) document.documentElement.style.setProperty('--tma-bg', t.bg_color)
      if (t.text_color) document.documentElement.style.setProperty('--tma-text', t.text_color)
      if (t.hint_color) document.documentElement.style.setProperty('--tma-muted', t.hint_color)
      if (t.button_color) document.documentElement.style.setProperty('--tma-accent', t.button_color)
    }
    const initData = webApp?.initData ?? ''
    setInitData(initData)
    if (!initData) {
      setError('Buka Mini App ini dari dalam Telegram ya bro.')
      return
    }
    load(initData)
  }, [])

  function load(id: string) {
    getMiniAppSummary(id).then(setData)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Pocket Ledger unavailable'))
  }

  async function saveCeiling() {
    if (!ceilingEdit) return
    const ceiling = Number(ceilingEdit.value.replace(/\D/g, '')) || 0
    try {
      await setBudgetCeiling(initData, ceilingEdit.id, ceiling)
      setCeilingMsg(ceiling > 0 ? `✅ Ceiling ${idr(ceiling)} tersimpan` : '✅ Ceiling dihapus')
      setCeilingEdit(null)
      load(initData)
    } catch (e) {
      setCeilingMsg(e instanceof Error ? e.message : 'Gagal simpan ceiling')
    }
  }

  return (
    <main className="tma-shell">
      <header className="tma-header">
        <p>💰 Pocket Ledger</p>
        <span className="tma-environment">🧪 TEST</span>
      </header>
      <section className="tma-content" aria-live="polite">
        {error && <div className="tma-state tma-error" role="alert">{error}</div>}
        {!error && !data && <div className="tma-state">Loading…</div>}
        {data && (
          <>
            <div className="tma-hero">
              <p className="tma-hero-hi">Halo {data.user.first_name} 👋 · Available Balance</p>
              <h1 className="tma-balance">{idr(data.position.available_balance)}</h1>
              <p className="tma-hero-hi">🧭 Net worth (aset − liabilitas): <strong>{idr(data.position.tracked_net_worth)}</strong>
                {data.position.tracked_liabilities > 0
                  ? ` · utang ${idr(data.position.tracked_liabilities)}` : ' · bebas utang 🎉'}</p>
              <div className="tma-hero-accounts">
                {data.position.asset_accounts.map((a) => (
                  <span className="tma-hero-chip" key={a.account_id}>
                    🏦 {a.name} · {idr(a.balance_as_of)}
                  </span>
                ))}
              </div>
            </div>

            <nav className="tma-nav">
              <button onClick={() => setShowAdd(true)}>➕ Transaksi</button>
              <button onClick={() => document.getElementById('tma-budget')?.scrollIntoView({ behavior: 'smooth' })}>📊 Budget</button>
              <button onClick={() => document.getElementById('tma-settings')?.scrollIntoView({ behavior: 'smooth' })}>⚙️ Settings</button>
            </nav>

            <div className="tma-card">
              <h2>💳 Liabilities</h2>
              {(data.position.liability_accounts ?? []).filter((l) => l.active !== false).length === 0
                ? <p className="tma-muted tma-hint">Belum ada liabilitas bro — bersih. Tambah di Settings kalau punya kartu kredit / utang.</p>
                : data.position.liability_accounts.filter((l) => l.active !== false).map((l) => (
                  <div className="tma-row" key={l.account_id}>
                    <span>💳 {l.name}{l.subtype ? <><br /><small className="tma-muted">{l.subtype.replaceAll('_', ' ')}</small></> : null}</span>
                    <strong className={l.balance_as_of > 0 ? 'tma-neg' : 'tma-pos'}>
                      {l.balance_as_of > 0 ? `utang ${idr(l.balance_as_of)}` : 'lunas ✅'}</strong>
                  </div>
                ))}
            </div>

            {data.budget && (
              <div className="tma-card">
                <h2 id="tma-budget">📊 Budget {data.budget.period.start_date} → {data.budget.period.end_date}</h2>
                <p className="tma-muted tma-hint">Tap kategori buat set/edit ceiling-nya bro.</p>
                {data.budget.parents.map((b) => {
                  const over = b.ceiling > 0 && b.actual > b.ceiling
                  return (
                    <div key={b.id}>
                      <button className="tma-row tma-row-btn"
                        onClick={() => setCeilingEdit(
                          ceilingEdit?.id === b.id ? null
                            : { id: b.id, value: b.ceiling ? String(b.ceiling) : '' })}>
                        <span>{b.name}</span>
                        <strong className={over ? 'tma-neg' : ''}>
                          {idr(b.actual)}{b.ceiling > 0 ? ` / ${idr(b.ceiling)}` : ' · set ceiling ✏️'}
                        </strong>
                      </button>
                      {b.ceiling > 0 && (
                        <div className="tma-bar">
                          <div className={over ? 'over' : ''}
                            style={{ width: `${Math.min(100, (b.actual / b.ceiling) * 100)}%` }} />
                        </div>
                      )}
                      {ceilingEdit?.id === b.id && (
                        <div className="tma-ceiling-edit">
                          <label>Ceiling {b.name} (Rp, 0 = hapus)
                            <input inputMode="numeric" value={ceilingEdit.value}
                              onChange={(e) => setCeilingEdit({ id: b.id, value: e.target.value.replace(/\D/g, '') })}
                              placeholder="500000" /></label>
                          <button className="tma-submit" onClick={saveCeiling}>💾 Save Ceiling</button>
                        </div>
                      )}
                    </div>
                  )
                })}
                {ceilingMsg && <p className="tma-muted">{ceilingMsg}</p>}
              </div>
            )}

            <div className="tma-card">
              <h2>📅 Monthly</h2>
              {data.monthly.map((m) => (
                <div className="tma-row" key={m.label}>
                  <span>{m.label}<br /><small className="tma-muted">🟢 {idr(m.income)} · 🔴 {idr(m.expense)}</small></span>
                  <strong className={m.surplus < 0 ? 'tma-neg' : 'tma-pos'}>{idr(m.surplus)}</strong>
                </div>
              ))}
            </div>

            {data.goals.length > 0 && (
              <div className="tma-card">
                <h2>🎯 Savings Goals</h2>
                {data.goals.map((g) => {
                  const pct = g.target_amount
                    ? Math.min(100, ((g.current_amount ?? 0) / g.target_amount) * 100) : 0
                  return (
                    <div key={g.id}>
                      <div className="tma-row">
                        <span>{g.name}</span>
                        <strong>{idr(g.current_amount ?? 0)}{g.target_amount ? ` / ${idr(g.target_amount)}` : ''}</strong>
                      </div>
                      {g.target_amount ? (
                        <div className="tma-bar tma-bar-goal"><div style={{ width: `${pct}%` }} /></div>
                      ) : null}
                    </div>
                  )
                })}
              </div>
            )}

            <div className="tma-card">
              <h2>🧾 Recent Activity</h2>
              {data.recent.map((tx) => {
                const delta = tx.tx_type === 'TRANSFER'
                  ? Math.max(...tx.movements.map((m) => Math.abs(m.balance_delta)), 0)
                  : tx.movements.reduce((s, m) => s + m.balance_delta, 0)
                const icon = tx.tx_type === 'INCOME' ? '🟢' : tx.tx_type === 'EXPENSE' ? '🔴' : '🔁'
                return (
                  <div className="tma-row" key={tx.id}>
                    <span>{icon} #{tx.id} {tx.description ?? tx.tx_type}<br />
                      <small className="tma-muted">{tx.tx_date}</small></span>
                    <span><strong className={delta < 0 ? 'tma-neg' : 'tma-pos'}>{idr(delta)}</strong>{' '}
                      <button className="tma-del" aria-label={`Edit ${tx.id}`}
                        onClick={() => {
                          const amt = Math.max(...tx.movements.map((m) => Math.abs(m.balance_delta)), 0)
                          setEdit({ id: tx.id, initial: {
                            type: tx.tx_type as EditInitial['type'], amount: amt,
                            accountId: tx.movements[0]?.account_id ?? 0,
                            toAccountId: tx.movements[1]?.account_id,
                            categoryId: tx.category_id ?? undefined,
                            description: tx.description ?? '', date: tx.tx_date,
                          } })
                          setShowAdd(true)
                          window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' })
                        }}>✏️</button>
                      <button className="tma-del" aria-label={`Delete ${tx.id}`}
                        onClick={() => {
                          if (confirm(`Hapus transaksi #${tx.id}?`))
                            deleteTransaction(initData, tx.id).then(() => load(initData))
                              .catch((e) => setError(String(e)))
                        }}>🗑️</button></span>
                  </div>
                )
              })}
            </div>

            <button className="tma-submit tma-cta" onClick={() => setShowAdd(!showAdd)}>
              {showAdd ? '✖️ Tutup Form' : '➕ Add Transaction'}
            </button>
            {showAdd && (
              <AddForm key={edit ? `edit-${edit.id}` : 'add'} initData={initData}
                accounts={data.position.asset_accounts}
                liabilities={(data.position.liability_accounts ?? []).filter((l) => l.active !== false)}
                balance={data.position.available_balance}
                netWorth={data.position.tracked_net_worth}
                budgetParents={data.budget?.parents ?? []}
                initial={edit?.initial}
                onSaved={edit ? async () => { await deleteTransaction(initData, edit.id); setEdit(null) } : undefined}
                onDone={() => load(initData)} />
            )}
            <div id="tma-settings"><Settings initData={initData} accounts={data.position.asset_accounts}
              onDone={() => load(initData)} /></div>
          </>
        )}
      </section>
    </main>
  )
}
