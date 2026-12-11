# Pocket Ledger

A single-household personal finance ledger: one FastAPI engine, three
front doors — a server-rendered web UI, a Telegram bot, and a Telegram
Mini App. All money is stored as integer rupiah; every financial write
goes through the same service layer, so balances reconcile no matter
which client created the transaction.

## Features

- **Accounts** — asset and liability accounts (cash, bank, savings,
  credit card, paylater, loans) with opening balances, reserved
  (savings-goal) accounts excluded from "available balance", and a
  net-worth view that turns red when liabilities exceed assets.
- **Transactions** — expense, income, transfer, and liability repayment;
  atomic multi-item / multi-movement writes, balance corrections,
  backdating up to 2 months into the matching budget period.
- **Budgets** — calendar-month or payday-anchored cycles, an overall
  limit (top-down) versus category ceilings and subcategory allocations
  (bottom-up), planning up to 3 periods ahead, allocated vs.
  unallocated comparison.
- **Categories** — parent categories with subcategories, expense/income
  types, delete-or-deactivate semantics that preserve history.
- **Savings goals** — target amount/date linked to a reserved account,
  per-period planned allocations.
- **Insights** — monthly income vs. expense bar chart (6 months) with
  month-to-month deltas, budget health, spending summaries.
- **Telegram Mini App** — bottom-tab mobile UI (Home / Transactions /
  Budget / Settings), multi-transaction queue with impact preview
  before saving, English UI.
- **Telegram bot** — balance/budget views and a guided transaction
  wizard with preview-and-confirm.
- **Safety** — Telegram `initData` HMAC validation, numeric user-ID
  allowlist, idempotent writes (safe retries), audit events, daily
  SQLite backups with integrity checks.

## Architecture at a glance

```mermaid
flowchart LR
    subgraph Clients
        WEB[Web UI<br/>Jinja + HTMX]
        BOT[Telegram bot<br/>python-telegram-bot]
        MINI[Telegram Mini App<br/>React + Vite]
    end
    FUNNEL[Tailscale Funnel<br/>public HTTPS]
    API[FastAPI app<br/>single financial engine]
    SVC[Service layer<br/>transactions / budgets / planning]
    DB[(SQLite<br/>SQLAlchemy + Alembic)]

    WEB --> API
    BOT -->|HTTP, allowlisted| API
    MINI --> FUNNEL --> API
    API --> SVC --> DB
```

Details, flow diagrams, the ERD, and the API catalog live in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Deploying from zero is
covered step by step in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Quickstart (local development)

Prerequisites: Python 3.13, Node.js 20+ (for the Mini App build).

```bash
git clone https://github.com/<owner>/pocket-ledger.git
cd pocket-ledger

python3 -m venv .venv
.venv/bin/pip install -r requirements.lock.txt

# Build the Mini App bundle (served by FastAPI at /miniapp)
cd features/telegram && npm ci && npm run build && cd ../..

# Create/migrate the local database (data/pocket_ledger.db by default)
.venv/bin/alembic upgrade head

# Run the app
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000/` for the web UI and
`http://127.0.0.1:8000/health` for the health check. The Mini App API
requires signed Telegram `initData`, so it only works inside Telegram
(see the deployment guide for the Funnel setup).

Run the tests:

```bash
.venv/bin/python -m pytest tests/ features/telegram/ -q
```

## Repository layout

| Path | What lives there |
| --- | --- |
| `app/` | FastAPI application: `api/` routers, `services/` business logic, `models/` SQLAlchemy domain, `security/` auth, `templates/` web UI |
| `features/telegram/` | Telegram bot (Python) and Mini App (React/TypeScript in `src/`, built to `dist/`) |
| `frontend/` | React web candidate UI |
| `migrations/` | Alembic migrations |
| `deploy/systemd/` | User systemd units for bots, TEST API, and backups |
| `scripts/` | Production backup script, bot lifecycle helper |
| `tests/` | Backend test suite (plus bot tests in `features/telegram/`) |
| `docs/` | Architecture, deployment, security design, Telegram handover |
| `compose.yaml`, `Dockerfile` | Production container (FastAPI + built Mini App) |
| `data/`, `production-data/` | SQLite databases (git-ignored, never commit) |

## Environments

| Environment | Purpose | Typical binding |
| --- | --- | --- |
| DEV | Local development web UI | `127.0.0.1:8012` (or your LAN, your choice) |
| TEST | Isolated Telegram testing with its own database | `127.0.0.1:8013` |
| PROD | Real ledger, Docker container | `127.0.0.1:8002` behind Tailscale Funnel |

Each environment has its own SQLite file and its own bot token.
Secrets live only in mode-600 `*.env*` files that are git-ignored;
see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the file names.

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — system design, flows, ERD, API catalog
- [Deployment](docs/DEPLOYMENT.md) — deploy from zero, update, rollback
- [Security design](docs/security/S1_SECURITY_FOUNDATION_DESIGN.md)
- [Telegram handover](docs/telegram/TELEGRAM_HANDOVER.md)
- [Bot lifecycle](docs/telegram/BOT_LIFECYCLE.md)

## License

Personal project; no license granted yet.
