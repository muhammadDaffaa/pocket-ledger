# Pocket Ledger — System Flow

Snapshot 30 Dec 2026 · Production commit `e435eeb` · branch `feature/telegram-miniapp`

## Architecture

```mermaid
flowchart LR
  subgraph Telegram
    A[Alex] --> PB[Production bot<br/>reply buttons + Mini App menu]
    W[Wife] --> PB
    A --> DB[Dev bot<br/>UAT only]
  end
  subgraph Pi[Raspberry Pi]
    PB --> BOT[Bot process<br/>0-token deterministic replies]
    PB --> API[FastAPI :8002 Production]
    DB --> UAT[FastAPI :8015 UAT<br/>dummy DB]
    BOT --> DBS[(SQLite Production DB)]
    API --> DBS
    UAT --> TDB[(SQLite TEST dummy DB)]
    API --> MINI[Mini App static dist<br/>React 19 + Vite + TS]
  end
  PB -. Tailscale Funnel HTTPS .-> API
  G[Gmail intake<br/>BCA / Jago / GoPay] --> DRAFT[Draft queue]
  DRAFT --> BOT
  BOT -->|Confirm only| DBS
```

- **Production**: bot + API on Pi, Mini App served by the API, exposed to Telegram
  via Tailscale Funnel (HTTPS). HTML `no-store`, hashed assets `immutable`,
  menu-button URL versioned per deploy (cache-bust).
- **UAT**: separate port + dummy DB + dev bot. Production data never enters UAT;
  screenshots in this package are dummy TEST data.
- **Reply buttons** are deterministic code (0 LLM tokens), live data,
  utilization bars for budget / CC limit / debt-vs-assets.

## Read flow (Mini App)

1. Telegram opens Mini App, passes signed `initData`.
2. Frontend calls `/api/miniapp/*` with `X-Telegram-Init-Data` header.
3. API verifies the Telegram signature + allowlisted user, then reads SQLite.
4. Key endpoints: `summary` (position, budget, debt health, dividend),
   `form-data`, `transactions/history`, `insights/period-comparison`,
   `insights/expense-by-category`, `insights/account-trend`,
   `insights/account-breakdown` (spending by account + burn rate),
   `insights/custom-range`, `recurring-calendar`.
5. Numbers always come from the API. USD shown separately, never FX-converted
   with an estimate; US→IDR uses the actual broker/email figure.

## Write flow (Confirm-only, never direct)

```mermaid
flowchart LR
  SRC[Add sheet / Gmail / OCR / manual] --> D[Editable draft]
  D --> C{Confirm?}
  C -->|yes| TX[Transaction + movements<br/>written once, idempotent]
  C -->|no / cancel| X[Discarded, nothing written]
  TX --> BAL[Balances + budget + debt<br/>recomputed from movements]
```

- Every write starts as an **editable draft**; only Confirm writes.
- Balance corrections are signed, currency-explicit, reason/evidence required;
  history is never deleted — corrections are new records.
- Wife: Production only, read views + Claim button is her sole write;
  her balance is never tracked (reimbursement = Alex's debt, settled via Repay).
- CC payments and personal-debt payments are **Repay**, not Expense.
- Zero/paid debts and paid obligations disappear from the dashboard automatically.

## Data rules baked into the UI

- One time basis: payday cycle (25th), never mixed with calendar month
  (custom date range in Insight is explicit and labelled).
- Budget %: numerator and denominator both budgeted categories only;
  no-ceiling categories show "not budgeted yet", never "over by".
- Safe per day = (available − bills due before payday) / days left.
- Dividend RECEIVED / EXPECTED / ESTIMATE always separated, never summed
  without a label; forecast labelled estimate, not a promise.
- Investment capital for Journey ladder/forecast comes from investment
  accounts via API (excludes RDN settlement cash), yield assumption 5%
  labelled until yield-on-cost is verified.
- Warning colours: debt > assets red, assets > debt green, equal neutral —
  always with a text label, not colour alone.

## Deploy flow

1. Build + tests on branch; dummy-data UAT on dev bot.
2. Alex UAT pass → explicit go → backup DB + old dist (rollback kept).
3. Merge to `feature/telegram-miniapp`, deploy dist + restart API/bot only.
4. Verify: health 200, bundle hash live via Funnel, signed summary 200,
   menu-button cache version bumped (Alex + wife), GitHub push with
   remote HEAD = local verified.
