import './architecture.css'

// Compact in-app architecture (V2.2 Phase E), Settings > About.
// Only real components (docs/ARCHITECTURE.md); the auth boundary is
// the FastAPI Mini App API validating Telegram initData. Rendered
// inside the lazy Settings chunk; no values, no secrets, no hosts
// beyond component roles.

const NODES: { label: string; note: string; boundary?: boolean }[] = [
  { label: '📱 Telegram Mini App (React)',
    note: 'this app · Home / Transactions / Budget / Perjalanan / Settings' },
  { label: '🌐 Tailscale Funnel (public HTTPS)',
    note: 'Telegram requires HTTPS; forwards to the API on the Pi' },
  { label: '🔐 FastAPI · /api/miniapp/* — auth boundary',
    note: 'every request carries Telegram initData; server verifies '
      + 'HMAC signature + freshness + user allowlist before any data',
    boundary: true },
  { label: '⚙️ Service layer (app/services)',
    note: 'transactions, budgets/planning, KPIs, allocation, '
      + 'reimbursement, debt health — all business rules live here' },
  { label: '🗄️ SQLite database',
    note: 'single source of truth · integer rupiah · '
      + 'TEST and Production use separate databases' },
]

export default function ArchitectureDiagram() {
  return (
    <details className="pl-arch">
      <summary>🏗️ How Pocket Ledger works (architecture)</summary>
      <ol className="pl-arch-flow"
        aria-label="Pocket Ledger architecture diagram">
        {NODES.map((n, i) => (
          <li key={n.label} className="pl-arch-item">
            {i > 0 && (
              <svg className="pl-arch-arrow" viewBox="0 0 24 28"
                aria-hidden="true" focusable="false">
                <path d="M12 2 V20 M5 14 L12 22 L19 14" fill="none"
                  stroke="currentColor" strokeWidth="2.5"
                  strokeLinecap="round" strokeLinejoin="round" />
              </svg>)}
            <div className={n.boundary
              ? 'pl-arch-node pl-arch-boundary' : 'pl-arch-node'}>
              <strong>{n.label}</strong>
              <span>{n.note}</span>
            </div>
          </li>
        ))}
      </ol>
      <p className="pl-muted pl-hint">
        Same engine, other clients: the Telegram bot (separate
        process, allowlisted, preview-and-confirm writes). The Web
        UI (Jinja + HTMX) is home LAN only. Gmail intake only
        creates drafts. Nothing is written without Confirm.
      </p>
      <details className="pl-arch-text">
        <summary>Text version — architecture</summary>
        <ol>
          {NODES.map((n) => (
            <li key={n.label}>{n.label}: {n.note}.</li>
          ))}
          <li>Telegram bot and Web UI are additional clients of the
            same service layer and database.</li>
        </ol>
      </details>
    </details>
  )
}
