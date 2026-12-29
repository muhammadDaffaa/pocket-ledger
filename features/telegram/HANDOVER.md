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
