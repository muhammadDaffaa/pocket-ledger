# 🏗️ Pocket Ledger — Architecture

Pocket Ledger is a single-household modular monolith. One FastAPI
process is the only financial engine and source of truth; the web UI,
the Telegram bot, and the Telegram Mini App are all clients of it.
Money is stored as integer rupiah everywhere — no floats, no rounding
drift.

## 🧭 System overview

```mermaid
flowchart TB
    subgraph Clients
        WEB[Web UI<br/>Jinja + HTMX + Alpine]
        BOT[Telegram bot<br/>features/telegram/bot.py]
        MINI[Telegram Mini App<br/>React, features/telegram/src]
    end

    FUNNEL[Tailscale Funnel<br/>public HTTPS, port 443]
    CADDY[Reverse proxy on LAN<br/>optional]

    subgraph Host[Single host, small Linux host]
        subgraph PROD[Production container]
            API[FastAPI app.main:app<br/>127.0.0.1:8002]
            DIST[Mini App bundle<br/>served at /miniapp]
        end
        TESTAPI[TEST API<br/>127.0.0.1:8013]
        DEVAPI[DEV API<br/>:8012]
        BOTD[Bot processes<br/>systemd user services]
        TIMER[Backup timer<br/>systemd]
    end

    PDB[(production-data/<br/>pocket_ledger.db)]
    TDB[(data/<br/>telegram-test.db)]
    DDB[(data/<br/>pocket_ledger.db)]
    BKP[(Backups<br/>online SQLite backup)]

    WEB --> CADDY --> API
    MINI --> FUNNEL --> API
    BOT --> BOTD -->|HTTP| API
    BOTD -->|HTTP, test bot| TESTAPI
    API --> PDB
    TESTAPI --> TDB
    DEVAPI --> DDB
    TIMER --> BKP
    PDB -.-> BKP
```

Key points:

- **FastAPI engine** (`app/main.py`) mounts the web routers, the
  versioned API, the Mini App API (`/api/miniapp/*`), and the built
  Mini App bundle at `/miniapp`. `GET /health` is the liveness probe
  used by Docker and systemd checks.
- **Service layer** (`app/services/`) owns all business rules:
  `transactions.py` (atomic expense/income/transfer/repayment,
  corrections, idempotency), `planning.py` (budget periods, ceilings,
  savings goals), `settings.py` (accounts/categories, incl. the
  optional per-card `credit_limit`), `kpis.py` (available balance vs.
  net worth), `catalog.py` (read models), and `debt_health.py`
  (deterministic, zero-token whole-debt vs. income: credit cards +
  loans + paylater + personal debts + outstanding reimbursement
  claims, debt-service ratio, utilization, per-liability remaining
  progress and whole-debt composition from recorded bases only).
  Routers never write
  tables directly.
- **Web UI** (`app/templates/`, Jinja + HTMX) is the admin/planning
  surface: master data, budgeting workspace, history, reports.
- **Telegram bot** (`features/telegram/bot.py`) is a separate process
  (systemd user service). It talks HTTP to the API, enforces a numeric
  user-ID allowlist in private chats, and runs a preview-and-confirm
  wizard for writes. Separate bot instances serve TEST and PROD.
- **Mini App** (`features/telegram/src/`, React + Vite, base path
  `/miniapp/`) is the daily mobile UI: Home / Transactions / Budget /
  Settings tabs, a multi-transaction queue with impact preview,
  charts, and budget planning. It is built to `features/telegram/dist/`
  and copied into the production image.
- **Tailscale Funnel** exposes the production API over public HTTPS
  (Telegram requires HTTPS for Mini Apps) without opening router
  ports. Only `/miniapp` and `/api/miniapp/*` need to be reachable;
  every Mini App request is authenticated (below).
- **Docker** runs production: `compose.yaml` builds the `Dockerfile`
  (Python 3.13 slim, uvicorn on container port 8000, published to
  `127.0.0.1:8002`), mounts `./production-data` as `/data`, and mounts
  the bot env files read-only so the API can validate `initData`.
- **systemd user services** (`deploy/systemd/`) run the prod bot, the
  test bot, the TEST API, and the daily backup timer, all with
  `Restart=on-failure` where applicable and linger enabled so they
  survive reboot.

## 🌍 Environments

| | DEV | TEST | PROD |
| --- | --- | --- | --- |
| Process | uvicorn directly | uvicorn via systemd | Docker container |
| Binding | `:8012` | `127.0.0.1:8013` | `127.0.0.1:8002` |
| Database | `data/pocket_ledger.db` | `data/pocket-ledger-telegram-test.db` | `production-data/pocket_ledger.db` |
| Bot | dev bot, wizard preview-only | same dev bot | prod bot, writes enabled |
| Mini App | via TEST API | via TEST API | via Funnel to PROD |
| Writes flag | off by default | Mini App writes on, bot writes off | both on |

The API reports its environment (`POCKET_LEDGER_ENV`) in Mini App
responses so the UI badge always shows PRODUCTION or TEST truthfully.

## 🔐 Security model

- **Mini App `initData`**: every `/api/miniapp/*` request carries the
  raw Telegram `initData` in the `X-Telegram-Init-Data` header. The
  server recomputes the HMAC-SHA256 signature with the bot token
  (`WebAppData` secret derivation), rejects signatures older than
  1 hour, and checks the user ID against the allowlist. The unsigned
  `initDataUnsafe` object is never trusted. Tokens for both the dev
  and prod bots are accepted, so either bot can open the Mini App.
- **Allowlist**: only numeric Telegram user IDs listed in
  `TELEGRAM_ALLOWED_USER_IDS` may use the bot or Mini App, private
  chats only.
- **Write gates**: `POCKET_LEDGER_MINIAPP_WRITES_ENABLED` and the bot
  write flags default to off; each environment opts in explicitly.
  The bot only accepts API URLs for the TEST (`:8013`) and PROD
  (`:8002`) ports.
- **Idempotency**: financial writes accept an idempotency key; the
  same key + same payload replays the original result, the same key +
  different payload returns 409. Records live in
  `idempotency_records`, written atomically with the transaction.
- **Service credentials (TEST)**: hashed bearer credentials with
  viewer/operator/admin roles guard the TEST financial API
  (`app/security/`); actor attribution is propagated into audit events.
- **Audit**: `audit_events` records operation, source, actor, entity,
  and correlation ID for financial changes.
- **Secrets**: bot tokens and allowlists live only in mode-600,
  git-ignored env files (`.env.telegram.local`,
  `.env.telegram.prod.local`, `features/telegram/telegram-*.env`).
  The web UI has no login by design for a trusted home LAN — do not
  expose it to the internet; the Funnel path is authenticated by
  `initData` instead.

## 🔄 Flows

### 💸 Expense end to end (Mini App)

```mermaid
sequenceDiagram
    actor U as User
    participant M as Mini App
    participant F as Tailscale Funnel
    participant A as FastAPI /api/miniapp
    participant S as Service layer
    participant D as SQLite

    U->>M: Fill expense (amount, account, category, date, period)
    M->>F: POST /api/miniapp/transactions + initData header
    F->>A: HTTPS proxy to 127.0.0.1:8002
    A->>A: Validate initData HMAC + freshness + allowlist
    A->>A: Check writes gate, resolve budget period from date/selector
    A->>S: create expense (idempotency key)
    S->>D: Insert transaction + item + account movement (one DB tx)
    S->>D: Insert idempotency record + audit event
    D-->>S: Commit
    S-->>A: Transaction id
    A-->>M: 201 Created
    M->>A: GET /api/miniapp/summary
    A-->>M: Balances, budget health, recent transactions
    M-->>U: Updated Home (available, net worth, budget bars)
```

Backdating is allowed up to 2 calendar months; the expense lands in
the budget period covering its date (created from the cycle config if
missing), or in an explicitly selected period that matches the date.

### 🧾 Queue with impact preview

```mermaid
flowchart TD
    A[Add transaction to queue] --> B{More items?}
    B -->|yes| A
    B -->|no| C[Impact preview computed locally:<br/>available, net worth, budget per period]
    C --> D{User confirms?}
    D -->|edit item| A
    D -->|cancel queue| E[Discard, nothing written]
    D -->|Save all| F[POST each item with its own<br/>idempotency key and budget period]
    F --> G[Reload summary, show result]
```

The preview is advisory only; the server re-validates every item.
Each queue item is an independent idempotent write, so a partial
failure can be retried without duplicating the items that succeeded.

### 📊 Budget cycle planning

```mermaid
flowchart TD
    CFG[Budget config:<br/>calendar month or payday anchor 1-28] --> P0[Active period<br/>overall limit top-down]
    P0 --> CEIL[Category ceilings<br/>+ subcategory allocations bottom-up]
    CEIL --> CMP{Allocated vs overall}
    CMP -->|under| UN[Unallocated remainder shown]
    CMP -->|over| OVER[Over-allocated warning]
    P0 -->|Create next cycle<br/>copy ceilings| P1[Period +1]
    P1 -->|chain, max 3 ahead| P2[Period +2]
    P2 --> P3[Period +3]
    P3 -.->|4th rejected 422| X[Plan at most 3 periods ahead]
    P1 --> SEL[Planning selector:<br/>edit ceiling / overall per period]
```

Changing the cycle type applies from the next period; the active
period is never rewritten mid-flight. Empty non-active periods can be
deleted; periods with transactions cannot.

### 🔑 initData authentication

```mermaid
sequenceDiagram
    actor U as User
    participant T as Telegram client
    participant M as Mini App
    participant A as FastAPI

    U->>T: Open Mini App from bot menu
    T->>M: Load /miniapp with signed initData
    M->>A: GET /api/miniapp/summary<br/>X-Telegram-Init-Data: <raw initData>
    A->>A: Parse pairs, pop hash
    A->>A: secret = HMAC_SHA256(key="WebAppData", msg=bot token)
    A->>A: expected = HMAC_SHA256(secret, sorted key=value lines)
    alt signature mismatch or auth_date older than 1h
        A-->>M: 401
    else user ID not in allowlist
        A-->>M: 401
    else valid
        A-->>M: 200 summary + environment badge
    end
```

### 💾 Backup

```mermaid
flowchart LR
    TIMER[systemd timer<br/>daily 02:30 + jitter] --> SVC[backup service]
    SVC --> SCRIPT[scripts/backup_production.py]
    SCRIPT -->|SQLite online backup API| COPY[Timestamped copy<br/>mode 600, dir 700]
    COPY --> CHECK{integrity_check ok?}
    CHECK -->|yes| PRUNE[Keep newest 14]
    CHECK -->|no| DEL[Delete copy, exit non-zero]
```

The online backup API is safe while the app is running. Copy backups
off-device regularly; a backup on the same disk is not a backup.

## 🗄️ Data model (ERD)

15 tables. Amounts are integer rupiah. `transactions` is the header;
`transaction_items` carry category lines and `account_movements` carry
the signed balance deltas, so account balances are always derivable
and reconcilable.

```mermaid
erDiagram
    accounts ||--o{ account_movements : "moves"
    accounts ||--o{ savings_goals : "reserved for"
    accounts ||--o{ balance_corrections : "corrected"
    accounts ||--o{ asset_valuations : "valued"
    categories ||--o{ categories : "parent of"
    categories ||--o{ transaction_items : "classifies"
    categories ||--o{ budget_category_limits : "ceiling"
    categories ||--o{ budget_child_allocations : "allocation"
    categories ||--o{ category_account_links : "default suggestion for"
    accounts ||--o{ category_account_links : "suggests allocation"
    categories ||--o{ transactions : "allocation intent tag"
    budget_configs ||--o{ budget_periods : "generates"
    budget_periods ||--o{ budget_category_limits : "has"
    budget_periods ||--o{ budget_child_allocations : "has"
    budget_periods ||--o{ savings_goal_allocations : "plans"
    budget_periods ||--o{ transactions : "contains"
    savings_goals ||--o{ savings_goal_allocations : "planned in"
    transactions ||--o{ transaction_items : "lines"
    transactions ||--o{ account_movements : "deltas"
    transactions ||--o{ balance_corrections : "provenance"
    transactions ||--o{ idempotency_records : "replay guard"
    transactions ||--o{ audit_events : "audited"

    accounts {
        int id PK
        string name UK
        enum kind "ASSET or LIABILITY"
        string subtype
        bool is_reserved
        int opening_balance
        date opening_date
        bool active
    }
    categories {
        int id PK
        string name
        enum tx_type "EXPENSE, INCOME or ALLOCATION"
        int parent_category_id FK "nullable, subcategory"
        enum expense_classification
        bool active
    }
    category_account_links {
        int id PK
        int category_id FK "ALLOCATION category, default suggestion only"
        int account_id FK "destination account that pre-selects it"
    }
    budget_configs {
        int id PK
        enum cycle_type "CALENDAR_MONTH or PAYDAY"
        int payday_anchor "1-28, nullable"
        bool active
    }
    budget_periods {
        int id PK
        int budget_config_id FK
        date start_date
        date end_date
        int overall_limit
    }
    budget_category_limits {
        int budget_period_id PK,FK
        int category_id PK,FK
        int amount_limit
    }
    budget_child_allocations {
        int budget_period_id PK,FK
        int child_category_id PK,FK
        int planned_amount
    }
    savings_goals {
        int id PK
        string name
        int account_id FK
        int target_amount
        date target_date
        bool active
    }
    savings_goal_allocations {
        int savings_goal_id PK,FK
        int budget_period_id PK,FK
        int planned_amount
    }
    transactions {
        int id PK
        enum tx_type "EXPENSE INCOME TRANSFER etc"
        date tx_date
        string counterparty
        string description
        int budget_period_id FK "nullable"
        int allocation_category_id FK "nullable, ALLOCATION intent tag"
        int allocation_amount "nullable, signed snapshot"
    }
    transaction_items {
        int id PK
        int transaction_id FK
        int category_id FK
        int amount
        string description
    }
    account_movements {
        int id PK
        int transaction_id FK
        int account_id FK
        enum role
        int balance_delta
    }
    balance_corrections {
        int id PK
        int transaction_id FK
        int account_id FK
        int amount
        string reason
        date effective_date
        string classification
    }
    asset_valuations {
        int id PK
        int account_id FK
        int value
        date valuation_date
        string source_type
    }
    idempotency_records {
        int id PK
        string key
        string operation
        string payload_hash
        string actor
        int transaction_id FK "nullable"
    }
    audit_events {
        int id PK
        datetime created_at
        string operation
        string source
        string actor
        string entity_type
        int entity_id
        string correlation_id
    }
```

Schema changes go through Alembic (`migrations/versions/`); the app
never auto-creates tables in production.

## 🟣 Allocation intent tags

Allocation categories budget money movement that is not spending
(saving, car installment principal). Intent is chosen at
transaction time: a transfer or liability payment may carry one
optional ALLOCATION category tag
(`transactions.allocation_category_id`) with a signed amount
snapshotted at save time (`allocation_amount`). The period actual
is the sum of tagged movements in that window — the destination
account is irrelevant, untagged movements fill nothing, and a
subcategory tag rolls up to its parent. A tagged withdrawal out
of an account whose default suggestion is the chosen category
counts negative (un-fills); liability disbursement, expense, and
income can never be tagged, so allocation stays out of expense
reports and net worth is unchanged by the movement itself.

`category_account_links` is only a default-suggestion mapping:
when the destination account has a suggestion, the form
pre-selects that category and the user can change or clear it
before saving. Changing a suggestion never rewrites tagged
actuals, and existing movements are never backfilled with
invented tags.

## 📡 Mini App API catalog

Base path `/api/miniapp`. Every endpoint requires the
`X-Telegram-Init-Data` header; writes additionally require the writes
gate to be enabled. Errors are JSON with a friendly `detail` message;
validation problems return 422, auth problems 401.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/summary` | Position (available, net worth, liabilities), budget health per period (active + up to 3 ahead), monthly trend 6 months, goals, recent transactions, environment |
| GET | `/form-data` | Accounts, categories with subcategories, budget periods for selectors, writes flag, environment |
| POST | `/transactions` | Create expense / income / transfer / repayment; idempotent; optional explicit `budget_period_id` |
| DELETE | `/transactions/{id}` | Delete a transaction and its movements |
| POST | `/categories` | Create category or subcategory (parent must be expense) |
| DELETE | `/categories/{id}` | Hard-delete if unused, otherwise deactivate (parent deactivates children too) |
| POST | `/accounts` | Create asset or liability account with opening balance |
| DELETE | `/accounts/{id}` | Hard-delete if unused, otherwise deactivate and unreserve |
| POST | `/budget-ceiling` | Set a category ceiling for a period (0 removes) |
| POST | `/budget-allocations` | Set subcategory allocations for a parent in a period |
| POST | `/budget-config` | Set cycle type (calendar / payday anchor) |
| POST | `/budget-overall-limit` | Set the overall limit for a period |
| POST | `/budget-period` | Create current period, or next cycle (copy ceilings, max 3 ahead) |
| DELETE | `/budget-period/{id}` | Delete an empty non-active period |
| POST | `/savings-goals` | Create a goal linked to an account (marks it reserved) |

The web UI and bot use additional internal routers (`app/api/`);
`GET /health` returns service liveness without authentication.
