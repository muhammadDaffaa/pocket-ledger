# Telegram Mini App Open Items and Handover

**Status:** GO-LIVE 11 Dec 2026 (ahead of 25 Dec target). Mini App
LIVE on Production via Tailscale Funnel -> 127.0.0.1:8002.
Production writes enabled (POCKET_LEDGER_MINIAPP_WRITES_ENABLED=1,
POCKET_LEDGER_ENV=production). Bot @pocket_ledger_prod_bot LIVE.
**Branch:** `feature/telegram-miniapp`
**Date:** 11 Dec 2026 (updated go-live evening)

## Production state at go-live

- Deployed validated code only: full suite green before deploy,
  backup before each deploy, health/auth/category gates PASS.
- Master categories inserted: 12 parents (Salary income; Core
  Living, Food, Groceries, Transport, Lifestyle, Obligation,
  Health, Financial Allocation, Future/Sinking Fund, Baby Needs,
  Charity expense) + 37 subcategories = 49 total.
- Accounts and budget: default empty, awaiting Alex setup via
  Mini App Settings / Budget tab (payday cycle, overall limit,
  ceilings). Transactions 0 at switch.
- Environment badge dynamic from API (commit b0fc4d5):
  PRODUCTION in prod, TEST in TEST; no longer hardcoded.
- Mini App features: English UI, bottom tabs, hero moral signal,
  chart income vs expense 6 months + month-to-month, queue +
  impact preview, liabilities/repay, subcategory allocations,
  budget planning up to 3 periods ahead + period selector,
  backdated transactions max 2 months with period selector,
  delete/deactivate category/account/empty period.
- Rollback: `tailscale funnel --bg --https=443
  http://127.0.0.1:8013` returns Mini App to TEST.

## Open items

1. Alex: setup Production accounts + opening balances, budget
   period/cycle/ceilings, first real transaction + reconciliation.
2. DEV UAT final verdict + soak monitoring (logs, backup timer).
3. Freeze DEV after UAT PASS.
4. Signed Telegram actor assertion; credential rotation process.
5. Multi-user / isolated personal ledgers (not implemented).
6. Web-only gaps if Alex wants: history filters, balance
   correction, split transactions.

## Not authorized without Alex approval

- GitHub push / remotes
- Production changes outside approved plans
- Public exposure beyond the Mini App Funnel route
