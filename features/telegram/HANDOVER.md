# Pocket Ledger Mini App UI v2 — HANDOVER

Branch: `feature/miniapp-ui-v2` (from `feature/telegram-miniapp` @ a8eb8dc).
English UI (Alex, 29 Dec 2026). Production deploy only on Alex's explicit go per phase.

## Fase 1 — tokens + core + split + nav (29 Dec 2026)
- `src/design-tokens.css`: single token source (light+dark), sage/mint
  (#174c36 / #eef4ef / #17352a), system font, tabular numbers.
  Webfont preload removed; font files kept in repo, no longer bundled.
- `src/components/core.tsx` + `core.css`: new Ring (SVG, text-labelled
  percent), SegmentedTabs, EmptyState. Adopted per screen in later
  phases; old+new never mixed in one screen.
- `src/budgetSelect.ts`: pure budget selection extracted from App.tsx
  (789 -> 782 lines). No write logic changed; Confirm flow untouched.
- Nav already Home | Budget | Add | Transactions | Settings (English);
  Journey stays a separate page outside the 5 tabs. Add opens the
  add-transaction screen (bottom-sheet form is Fase 4).
- Tests updated to the new token contract (tokens.test, density,
  pressed-affordance, responsive) + new core.test.

## Size (gzip, initial chunk)
- Before: JS 112.09 kB + CSS 9.90 kB + webfont 25.04 kB.
- After: JS 112.09 kB + CSS 9.93 kB + webfont 0. Net about -25 kB.

## Validation
- `npm run build` PASS; full vitest suite PASS (see commit message).
- Screenshot harness (dummy TEST data only): 320/375/390/430/768/1440,
  overflowFails=0. Home 390 visually checked.

## Next
- Fase 2 Home (rings, 30-day trend, due list, last 5) — STOP for Alex.
- Open: same-day-N comparison + category delta need read-only backend
  endpoints (propose before Fase 3); CC due date not configured in data
  (show "not set"); API container on Pi still interim host process —
  fix before any backend-touching phase.

## Fase 2 — Home (29 Dec 2026)
- `src/screens/home-v2.tsx` + `home-v2.css`: new top section —
  available balance (tap opens accounts) + 30-day trend sparkline
  (read-only account-trend, honest empty/failure state), days to
  payday = period end − today, 3 rings (budget used / card limit /
  installments of income, "not set" when data missing), due list
  (overdue first, tap pays via existing flow), last 5 transactions.
- FX estimate removed from Home (actual broker figures only);
  USD accounts shown separate, not converted. Hide-balance mask,
  dark mode, environment badge preserved. Below-fold cards
  (safe-to-spend, recurring, accounts, liabilities, monthly,
  allocation, goals) unchanged; no write logic touched.
- Tests: home-v2.test (payday math, rings, overdue, empty states),
  home/setup-mask updated to v2 contract.
- Size gzip initial: JS 112.09 -> 113.28 kB, CSS 9.93 -> 10.39 kB.
- Validation: build PASS, screenshot harness dummy TEST data
  320–1440 light + 390 dark, overflowFails=0, Home 390 visually
  checked light+dark.
- Next: Fase 3 Budget sub-tabs — STOP for Alex. Same-day-N
  comparison + category delta still need read-only backend
  endpoints proposed first; Pi API container still interim host.

## Fase 3 — Budget sub-tabs: Insight + Utilization (29 Dec 2026)
- Budget tab gains SegmentedTabs Budget | Insight | Utilization.
  Existing Budget screen unchanged in logic; emoji removed (SVG
  trash icon), confirm labels emoji-free.
- New read-only backend: `GET /api/miniapp/insights/period-comparison`
  (`get_period_comparison` in app/services/kpis.py). Last up to 6
  started payday periods in vs out (INCOME/EXPENSE items by tx_date,
  transfers never expense), current vs previous at same day N,
  top-5 parent-category deltas. No current/previous period reported
  honestly. No schema/write change. Tests:
  tests/test_miniapp_period_comparison.py (4).
- `src/screens/insight-v2.tsx`: in/out bars (tap period = detail),
  day-N card + category up/down, balance/assets/debt trend
  (account-trend cycles, tap period chips). Honest empty states;
  older backend 404 shows unavailable, never invented numbers.
- `src/screens/utilization-v2.tsx`: budget per category
  used/remaining/over, card limit, debt payoff progress, savings
  targets, usable vs locked composition (USD separate, no FX).
  Summary-payload figures only.
- Home Insights entry (expense-by-category charts) kept reachable;
  not removed.
- Size gzip: initial JS 113.28 -> 113.78 kB, CSS 10.39 kB;
  lazy insight-v2 2.33 kB + utilization-v2 1.98 kB + budget-v2
  CSS 1.07 kB.
- Validation: build PASS; vitest 214/214; pytest period-comparison
  + insights/kpis 69/69; screenshots-v2 harness (dummy TEST only)
  390px light/dark/empty/long-minus, overflowFails=0, Insight +
  Utilization visually checked.
- Next: Fase 4 Add bottom sheet + Transactions. Production NOT
  deployed; Pi untouched.

## Fase 4 — Add bottom sheet + Transactions (29 Dec 2026)
- Add (center button, Home add/pay/date, edit) opens a bottom
  sheet wrapping the existing AddForm: write logic and Confirm
  flow untouched. Type labels Expense/Income/Transfer/Pay debt,
  big amount, account/category/note. Sheet height follows
  visualViewport and focused fields scroll into view, so the
  keyboard does not cover input or the sticky action bar
  (phone keyboard behaviour still needs Alex UAT).
- Transactions tab is a new grouped list: date groups with
  backend daily subtotals, search, account/category/type filters,
  title clamped to 2 lines, tap to edit, delete via existing
  Confirm sheet. RecentHistory component retained (tests) but no
  longer mounted.
- Backend read-only: history endpoint gains q/tx_type/account_id/
  category_id filters (existing catalog query) + daily_subtotals
  (income/expense item totals, transfers excluded). Count query
  category filter aligned with list (allocation category match).
  Tests: tests/test_miniapp_history_filters.py (2) + history (3).
- Emoji removed from AddForm; queue edit/remove are SVG icons.
- Size gzip: initial JS 113.78 -> 114.66 kB, CSS 10.39 -> 11.00 kB
  (sheet + transactions in initial chunk).
- Validation: build PASS; vitest 217/217 after contract updates;
  pytest history+filters+period-comparison 9/9; screenshots-v2
  390px light/dark/empty/long, overflowFails=0, Add sheet +
  Transactions visually checked.
- Next: Fase 5 Accounts + Settings. Production NOT deployed.

## Fase 5 — Accounts + Settings categories (29 Dec 2026)
- Settings accounts grouped Usable / Locked (reserved or
  non-liquid subtype) / Debt, one tappable row each; tap opens an
  action sheet (Edit / Delete). Delete still goes through the
  existing confirmation Sheet and write paths; no write-logic
  change. USD rows labelled "USD, separate", never converted.
- Categories are a collapsible list: subcategories (and the wife
  gift row) show only when the parent is expanded; tap a category
  for the action sheet (Edit / Delete, plus Edit suggestion for
  allocation categories via the existing suggestion editor).
- Emoji removed from the whole Settings screen; SVG icons
  (lock/pencil/trash/chevrons). Touch targets >= 44px,
  tabular numbers on account rows.
- Backend untouched in Fase 5 (no new endpoint needed).
- Size gzip: initial JS 114.66 -> 114.67 kB, CSS 11.00 kB;
  lazy Settings 7.49 kB JS + 0.88 kB CSS.
- Validation: build PASS; vitest 218/218 (new fase5 test +
  Settings contract updates for action-sheet flow);
  screenshots-v2 390px light/dark/empty/long, overflowFails=0,
  accounts + action sheet + categories visually checked.
- UI v2 Fase 3-5 complete, UAT-ready. Production NOT deployed;
  Pi untouched. Open UAT items: real Telegram phone keyboard on
  the Add sheet; branch backend needed in TEST for the Fase 3
  period-comparison endpoint and Fase 4 history filters/subtotals.

## Design pilot 30 Dec 2026 (Alex GO, UAT only)
Lucide 1.96.0 exact (named imports, icons.tsx API unchanged) +
Lighthouse 13.9.1 exact dev-only. Bundle initial JS gzip
113,197 -> 116,013 B (+2.8KB, within 10KB gate); CSS unchanged.
Tests 218/218, build PASS, Playwright dummy screenshots 320
(home/budget/add; script later timeout on add-sheet click intercept,
pre-existing harness issue). Lighthouse mobile lab shell (no Telegram
initData): performance 98, accessibility 100, best-practices 96,
LCP 2.2s, CLS 0, TBT 60ms — baseline only, not UX proof.
Impeccable pinned 98b3a9d TEST: NOT run — clone failed execution-risk
check, needs Alex explicit go to process that repo. DESIGN.md
reconciled (system font v2, no FX estimate, pilot gates).
Production untouched; deploy only on Alex go after UAT.
