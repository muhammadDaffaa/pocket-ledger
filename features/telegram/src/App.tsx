import { useEffect, useState } from 'react'
import { deleteTransaction, getMiniAppSummary, type MiniAppSummary } from './api'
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
            <p className="tma-muted">Halo {data.user.first_name} 👋 · Total Balance</p>
            <h1 className="tma-balance">{idr(data.position.available_balance)}</h1>
            <h2>🏦 Accounts</h2>
            {data.position.asset_accounts.map((a) => (
              <div className="tma-row" key={a.account_id}>
                <span>{a.name}</span><strong>{idr(a.balance_as_of)}</strong>
              </div>
            ))}
            {data.budget && (
              <>
                <h2>📊 Budget {data.budget.period.start_date} → {data.budget.period.end_date}</h2>
                {data.budget.parents.map((b) => (
                  <div key={b.id}>
                    <div className="tma-row">
                      <span>{b.name}</span>
                      <strong>{idr(b.actual)}{b.ceiling > 0 ? ` / ${idr(b.ceiling)}` : ''}</strong>
                    </div>
                    {b.ceiling > 0 && (
                      <div className="tma-bar"><div style={{ width: `${Math.min(100, (b.actual / b.ceiling) * 100)}%` }} /></div>
                    )}
                  </div>
                ))}
              </>
            )}
            <h2>📅 Monthly</h2>
            {data.monthly.map((m) => (
              <div className="tma-row" key={m.label}>
                <span>{m.label}<br /><small className="tma-muted">🟢 {idr(m.income)} · 🔴 {idr(m.expense)}</small></span>
                <strong>{idr(m.surplus)}</strong>
              </div>
            ))}
            {data.goals.length > 0 && (
              <>
                <h2>🎯 Savings Goals</h2>
                {data.goals.map((g) => (
                  <div className="tma-row" key={g.id}>
                    <span>{g.name}</span>
                    <strong>{idr(g.current_amount ?? 0)}{g.target_amount ? ` / ${idr(g.target_amount)}` : ''}</strong>
                  </div>
                ))}
              </>
            )}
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
                  <span><strong>{idr(delta)}</strong>{' '}
                    <button className="tma-del" aria-label={`Edit ${tx.id}`}
                      onClick={() => {
                        const amt = Math.max(...tx.movements.map((m) => Math.abs(m.balance_delta)), 0)
                        setEdit({ id: tx.id, initial: {
                          type: tx.tx_type as EditInitial['type'], amount: amt,
                          accountId: tx.movements[0]?.account_id ?? 0,
                          toAccountId: tx.movements[1]?.account_id,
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
            <button className="tma-submit" onClick={() => setShowAdd(!showAdd)}>
              {showAdd ? '✖️ Tutup Form' : '➕ Add Transaction'}
            </button>
            <Settings initData={initData} onDone={() => load(initData)} />
            {showAdd && (
              <AddForm key={edit ? `edit-${edit.id}` : 'add'} initData={initData}
                accounts={data.position.asset_accounts}
                initial={edit?.initial}
                onSaved={edit ? async () => { await deleteTransaction(initData, edit.id); setEdit(null) } : undefined}
                onDone={() => load(initData)} />
            )}
          </>
        )}
      </section>
    </main>
  )
}
