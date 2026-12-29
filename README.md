# 💰 Pocket Ledger

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-Bot%20%2B%20Mini%20App-26A5E4?logo=telegram&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

A single-household personal finance ledger: one FastAPI engine, three
front doors — a server-rendered web UI, a Telegram bot, and a Telegram
Mini App. All money is stored as integer rupiah; every financial write
goes through the same service layer, so balances reconcile no matter
which client created the transaction.

## ✨ Features

- 🏦 **Accounts** — asset and liability accounts (cash, bank, savings,
  credit card, paylater, loans) with opening balances, reserved
  (savings-goal) accounts excluded from "available balance", and a
  net-worth view that turns red when liabilities exceed assets.
- 💳 **Credit-card limit & utilization** — optional limit per credit-card
  account; the Liabilities card shows a utilization bar (amber from
  70%, red from 90%) with the remaining limit, computed from the
  recorded owed balance. Example: Rp2.000.000 owed on a Rp10.000.000
  limit renders as 20% used, Rp8.000.000 remaining. Empty limit =
  nothing shown.
- 🏥 **Debt vs income** — whole-debt health card: total debt (credit
  cards + loans + paylater + personal debts + outstanding household
  reimbursement claims) versus monthly income, plus a debt-service
  ratio from recurring liability payments (with a labelled 10%-of-owed
  estimate for cards without a recurring bill). A colour-by-debt-type
  stacked bar (loan teal, card orange, personal debt purple, paylater
  pink, reimbursement rose; card bar amber at 70% / red at 90% of limit)
  shows the whole-debt composition, and each liability shows its remaining
  balance with a progress bar only where a recorded basis exists:
  card owed vs. limit, other debt vs. recorded principal (opening
  balance plus later disbursements), reimbursement outstanding vs.
  total claims, and installments remaining from the linked recurring
  payment. No recorded basis = remaining balance only, never an
  invented original amount. Thresholds are shown as proposals, and
  every figure is deterministic SQL/code — zero LLM/API tokens at
  runtime.
- 🤝 **Personal debts** — money owed to a person is its own liability
  account (one per person, opening balance = amount owed); repayments
  use the Repay flow, never Expense, so budget ceilings are not hit
  twice and borrowed money is never counted as income.
- 💸 **Transactions** — expense, income, transfer, and liability repayment;
  atomic multi-item / multi-movement writes, balance corrections,
  backdating up to 2 months into the matching budget period.
- 📊 **Budgets** — calendar-month or payday-anchored cycles, an overall
  limit (top-down) versus category ceilings and subcategory allocations
  (bottom-up), planning up to 3 periods ahead, allocated vs.
  unallocated comparison.
- 🏷️ **Categories** — parent categories with subcategories, expense/income
  types, delete-or-deactivate semantics that preserve history.
- 🎯 **Savings goals** — target amount/date linked to a reserved account,
  per-period planned allocations.
- 🌱 **Journey (dividend tracker)** — verified received dividends only in
  the hero total, per-position P/L and total return including received
  dividends, a dividend calendar that keeps EXPECTED and RECEIVED
  separate (never summed), and a next-dividend card with cum/pay
  countdown. Projections come only from announced dividends with the
  basis written out; otherwise the UI says "no estimate". Missing
  prices stay MISSING, never zero. A broker-PDF import that parses
  into an editable Confirm-only draft exists behind a test-only gate
  and returns 404 in Production until explicitly enabled.
- 📈 **Insights** — expense stacked by parent category with a
  Cycle/Month toggle (Cycle buckets by assigned budget period,
  aligned with ceilings; Month by calendar transaction date;
  averages divide by active buckets only and say so, cycle delta
  gated at 3 full cycles), a Balance trend card (Available /
  Total assets / Debt as distinct IDR series reconstructed from
  opening balances + movements, 30 daily or 6 cycle-end snapshots,
  one optional account line, balance-correction buckets marked †
  as recorded balance/seeding rather than growth, non-IDR accounts
  excluded from IDR totals with no invented FX), cash-flow trend,
  budget health and spending summaries. Trend endpoints are
  read-only: `GET /api/miniapp/insights/expense-by-category`
  (`mode=cycle|month`) and `GET /api/miniapp/insights/account-trend`
  (`range=30d|cycles`, optional `account_id`).
- 📱 **Telegram Mini App** — bottom-tab mobile UI (Home / Transactions /
  Budget / Settings), multi-transaction queue with impact preview
  before saving, English UI.
- 🤖 **Telegram bot** — reply-button views (balance, monthly summary,
  budget, investment, reimbursement, intake drafts) read live from
  the API on every tap (deterministic, no LLM/token in the button
  path) and carry an "Updated: … WIB · live data" stamp; guided
  transaction wizard with preview-and-confirm. Balance keeps
  Available (liquid) clearly separate from reserved/investment
  accounts (never counted as available, negative balances flagged);
  the Investment view shows recorded investment accounts, the
  holdings snapshot (cost/value/P&L, missing prices labelled
  MISSING), and received vs expected dividends kept separate.
  IDR and USD are never converted with an FX estimate in these
  views — a currency conversion is recorded at the actual
  broker/bank figure when it happens.
- 📬 **Gmail on-demand intake** — tap "🔍 Cek Gmail" in Telegram to pull
  BCA/Jago/GoPay transaction emails as editable drafts (read-only Gmail
  access, Confirm-only, no cron polling). Step-by-step setup:
  [docs/GMAIL-ON-DEMAND-SETUP.md](docs/GMAIL-ON-DEMAND-SETUP.md) (Bahasa Indonesia).
- ⚖️ **Balance-correction drafts** — an operator can enqueue a
  `balance_correction` draft through the same intake queue
  (`scripts/gmail_intake_enqueue.py`, explicit `--target`): signed
  amount in the account's minor unit (whole rupiah for IDR, cents
  for USD), declared currency that must match the account,
  classification, reason and evidence are all required, and email
  sources can never create one. Enqueueing writes nothing; the
  owner reviews the editable Telegram draft and only Confirm
  writes, idempotently, through
  `POST /api/v1/transactions/balance-corrections`. Identical
  re-enqueues dedupe by deterministic message hash/fingerprint,
  and queued drafts are owner-only.
- 🔐 **Safety** — Telegram `initData` HMAC validation, numeric user-ID
  allowlist, idempotent writes (safe retries), audit events, daily
  SQLite backups with integrity checks.

## 🏗️ Architecture at a glance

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

## 🧭 Which deployment path should you choose?

Start from your goal, not from the tooling:

```mermaid
flowchart TD
    START([What is your goal?]) --> TRY{Just try it out?}
    TRY -->|Yes| DOCKER_Q{Comfortable<br/>with Docker?}
    DOCKER_Q -->|Yes| A[🐳 A. Docker quickstart<br/>web UI in minutes]
    DOCKER_Q -->|No| B[🐍 B. venv + uvicorn<br/>local development]
    TRY -->|No| DAILY{Daily use in<br/>Telegram Mini App?}
    DAILY -->|Yes| C[✈️ C. Docker + bot + Funnel<br/>Mini App on your phone]
    DAILY -->|No, long-term<br/>self-hosting| D[🚀 D. Full production<br/>systemd + backups + rollback]
    B -.->|want to contribute / hack| DEV[🛠️ Develop locally,<br/>tests + hot reload]
```

| Path | How | Pros | Cons |
| --- | --- | --- | --- |
| 🐳 **A. Docker only** | [Docker quickstart](#-run-with-docker-quickstart) below | Fastest try-out, isolated, data in a volume | No Telegram Mini App/bot; needs Docker + Node for the bundle |
| 🐍 **B. No Docker** | [Local development](#%EF%B8%8F-quickstart-local-development): venv + Alembic + uvicorn | No Docker needed, easiest to debug/hack | You manage Python/Node versions; not a production setup |
| ✈️ **C. Docker + Telegram** | A + bot process + Tailscale Funnel (levels 2–3 below) | Mini App + bot on your phone, daily-driver ready | Needs a bot token, public HTTPS, host stays on |
| 🚀 **D. Full production** | [Deployment guide](docs/DEPLOYMENT.md): C + systemd + backups | Auto-restart, daily backups, documented update/rollback | Most moving parts to operate |

Rule of thumb: **A** to evaluate, **B** to develop, **C** for daily
personal use, **D** when the data matters and downtime would hurt.

## 🐳 Run with Docker (quickstart)

The fastest way to try Pocket Ledger. You need Docker with Compose and
Node.js 20+ (only to build the Mini App bundle the image copies in).

```bash
git clone https://github.com/<owner>/pocket-ledger.git
cd pocket-ledger

# Build the Mini App bundle first: it is git-ignored and the
# Dockerfile copies features/telegram/dist into the image.
cd features/telegram && npm ci && npm run build && cd ../..

# Compose mounts these two files read-only; empty placeholders are
# fine for a web-UI-only try-out (see Telegram setup below).
touch .env.telegram.local .env.telegram.prod.local
mkdir -p production-data

# Initialize the database schema (the app does not auto-create tables)
python3 -m venv .venv && .venv/bin/pip install -r requirements.lock.txt
DATABASE_URL=sqlite:///$PWD/production-data/pocket_ledger.db \
  .venv/bin/alembic upgrade head

docker compose up -d --build
curl -s http://127.0.0.1:8002/health
```

Open `http://127.0.0.1:8002/` for the web UI. Create your accounts and
categories under Settings, set a budget period, and start recording.

### 📦 What is inside the Docker image

| Piece | Detail |
| --- | --- |
| 🐍 Base | `python:3.13-slim`, dependencies from `requirements.lock.txt` |
| ⚡ App | FastAPI (`app/`) + Alembic migrations, served by uvicorn on container port `8000` |
| 🌐 Web UI | Server-rendered Jinja/HTMX templates inside `app/` |
| 📱 Mini App | Pre-built React bundle copied to `features/telegram/dist/`; served at `/miniapp/` |
| 🗄️ Database | SQLite file on the `/data` volume (`./production-data` on the host), so data survives image rebuilds |
| 🔌 Published port | `127.0.0.1:8002` on the host only (loopback by design) |
| ⚙️ Env vars | `POCKET_LEDGER_ENV=production`, `POCKET_LEDGER_MINIAPP_WRITES_ENABLED=1`, `DATABASE_URL` pointing at `/data` (all set in `compose.yaml`) |
| 🔑 Bot env files | `.env.telegram.local` + `.env.telegram.prod.local` mounted read-only for `initData` validation |

The Telegram **bot itself does not run in the container** — it is a
separate Python process (systemd user service in production, see
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

### 🚀 Three deployment levels

| Level | What you run | What works | What you need |
| --- | --- | --- | --- |
| 🐳 1. Docker only | `docker compose up` | Web UI, full ledger/budget features | Docker + Node for the bundle build |
| 🤖 2. Docker + Telegram bot | Level 1 + bot process | + bot balance/budget/wizard in Telegram | A Telegram bot (below) |
| 🚀 3. Full production | Level 2 + Tailscale Funnel + systemd + backups | + Mini App inside Telegram, auto-restart, daily backups | A host that stays on, Tailscale account |

Honest note: the Mini App only opens inside Telegram (it requires
signed `initData`), and Telegram requires a public HTTPS URL for it —
that is what Tailscale Funnel provides in level 3. At level 1 the
web UI is the front door; nothing is lost functionally.

### ✈️ Telegram prerequisite (levels 2-3)

You need a Telegram account and your own bot. One-time setup:

1. In Telegram, talk to **@BotFather** → `/newbot` → pick a name and
   username. BotFather gives you a **bot token** — treat it like a
   password, never commit or share it.
2. Find your **numeric user ID**: message **@userinfobot** (or any
   ID bot) and note the number. This is the allowlist — only listed
   IDs can use your bot and Mini App.
3. Put both into `.env.telegram.prod.local` in the repo root
   (copy [.env.example](.env.example), then `chmod 600` it):

   ```bash
   TELEGRAM_BOT_TOKEN=<token from BotFather>
   TELEGRAM_ALLOWED_USER_IDS=<your numeric ID, comma-separate more>
   ```

4. Run the bot process against the API
   (`POCKET_LEDGER_API_URL=http://127.0.0.1:8002`,
   `POCKET_LEDGER_WRITES_ENABLED=1`); the systemd unit and exact
   commands are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
5. For the Mini App (level 3): expose the API over public HTTPS
   (Tailscale Funnel in the guide), then in BotFather set the bot's
   **menu button** URL to `https://<your-host>/miniapp/`.

## 🛠️ Quickstart (local development)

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

## 🗂️ Repository layout

| Path | What lives there |
| --- | --- |
| `app/` | FastAPI application: `api/` routers, `services/` business logic, `models/` SQLAlchemy domain, `security/` auth, `templates/` web UI |
| `features/telegram/` | Telegram bot (Python) and Mini App (React/TypeScript in `src/`, built to `dist/`) |
| `migrations/` | Alembic migrations |
| `deploy/systemd/` | User systemd units for bots, TEST API, and backups |
| `scripts/` | Production backup script, bot lifecycle helper |
| `tests/` | Backend test suite (plus bot tests in `features/telegram/`) |
| `docs/` | Architecture, deployment, security design, Telegram handover |
| `compose.yaml`, `Dockerfile` | Production container (FastAPI + built Mini App) |
| `data/`, `production-data/` | SQLite databases (git-ignored, never commit) |

## 🌍 Environments

| Environment | Purpose | Typical binding |
| --- | --- | --- |
| DEV | Local development web UI | `127.0.0.1:8012` (or your LAN, your choice) |
| TEST | Isolated Telegram testing with its own database | `127.0.0.1:8013` |
| PROD | Real ledger, Docker container | `127.0.0.1:8002` behind Tailscale Funnel |

Each environment has its own SQLite file and its own bot token.
Secrets live only in mode-600 `*.env*` files that are git-ignored;
see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the file names.

## 📚 Documentation

- [Architecture](docs/ARCHITECTURE.md) — system design, flows, ERD, API catalog
- [Deployment](docs/DEPLOYMENT.md) — deploy from zero, update, rollback
- [Gmail on-demand setup](docs/GMAIL-ON-DEMAND-SETUP.md) — "Cek Gmail" button, Gmail read-only OAuth step by step (Bahasa Indonesia)
- [Security design](docs/security/S1_SECURITY_FOUNDATION_DESIGN.md)
- [Telegram handover](docs/telegram/TELEGRAM_HANDOVER.md)
- [Bot lifecycle](docs/telegram/BOT_LIFECYCLE.md)

## 📄 License

Personal project; no license granted yet.
