# UI System — Mini App enhancement log

Branch `feature/ui-system` from baseline `9fdcd3b` (28 Dec 2026).
Mini App only; sage/mint evolution; no Production/data/write-path
changes. Gates: G0 audit, G1 tokens, G2 split App.tsx, G3 core
components, G4 Home, G5 Transactions/Add, G6 Budget, G7 Settings,
G8 Perjalanan. Each gate stops for owner approval.

## G0 — Audit confirmation (28 Dec 2026)

Verified from code at `9fdcd3b`:

- `features/telegram/src/App.tsx` 1,374 lines;
  `features/telegram/src/styles.css` 1,258 lines, 124 hex
  occurrences / 72 unique, `:root` token layers overridden at
  least 5 times (11–21 Dec 2026).
- 15 inline `style={{...}}`, 16 hardcoded hex in `.tsx`.
- 26 frontend test files (21 `*.test.tsx` + 5 `*.test.ts`).
- No CI workflow in `.github/` (only `copilot-instructions.md`).
- Playwright is not a direct dependency; screenshots stay MISSING
  until the owner approves a screenshot tool or manual TEST shots.
- Native `confirm()` inventory (13): AddForm.tsx:487 (cancel
  queue), App.tsx:458, 496, 526, 541, 1316, DividendCard.tsx:47,
  RecurringCard.tsx:210, 225, Reimbursement.tsx:211,
  Settings.tsx:232, 246, 260. All destructive or money-state
  confirmations; replaced by Sheet/Dialog in G3+.

## G1 — Token consolidation (28 Dec 2026)

- One token block at the top of `styles.css`: semantic names
  (`--bg`, `--surface`, `--surface-sage(-soft)`, `--surface-mint`,
  `--surface-due`, `--surface-input`, `--text`, `--text-muted`,
  `--text-accent`, `--accent`, `--accent-text`, `--border`,
  `--pos`, `--neg`, `--warn`) for light + dark.
- Legacy names (`--tma-*`, `--card`, `--sage*`, `--mint-bar`,
  `--due-bg`, `--input-bg`, `--forest-text`) kept as aliases so
  pre-G3 components render identically.
- Values are the exact effective values of the last dated layer;
  verified by resolving the cascade before/after (zero visual
  diff at token level) and locked by `src/tokens.test.ts`.
- Dated `:root` override layers removed; do not add new ones.
  New components (G3+) use semantic names only.

Validation G1 (Muse VM, Node v24.22.1): typecheck pass; build pass
(36 modules); frontend tests 104 passed / 2 failed — the 2 failures
(`settings-savings-goal.test.tsx`) reproduce identically on the
unmodified baseline `9fdcd3b`, so they are pre-existing, not G1.
New `tokens.test.ts` 4/4 pass. Screenshots MISSING (no screenshot
tool approved yet; token-level zero-diff proof above instead).

## G2 — Split App.tsx (28 Dec 2026)

- `App.tsx` 1,374 → 676 lines. State, handlers, data loading and tab
  routing stay in App; extracted screens receive typed props only.
- `src/ui-shared.tsx`: fmtDate, periodLabel, load/saveUiState,
  errText, Tab/TABS, Collapsible.
- `src/Shell.tsx`: header (title page-swap, environment badge, mask
  + theme toggles), page switch, bottom tab bar with center Add.
- `src/screens/Home.tsx`: hero, safe-to-spend, setup checklist,
  recurring, accounts/liabilities/monthly collapsibles
  (MonthlyCard/MonthlyChart/mom moved with it; its own view state
  behaves as before). Allocation/goals cards stay in App and are
  passed as slots (goals also renders on Budget).
- `src/screens/Budget.tsx`: budget-vs-actual, categories/ceiling
  editing, budget cycle config, periods. Save-config and
  delete-period handlers stay in App as callbacks.
- Transactions and Settings JSX remain in App until G5/G7.
- No `styles.css` change (built CSS bundle hash unchanged),
  no copy change, 13 native `confirm()` unchanged.

Validation G2 (Muse VM, Node v24.22.1): typecheck pass; build pass
(40 modules); frontend tests 104 passed / 2 failed — identical to
the G1/baseline result (pre-existing `settings-savings-goal`
failures), no new failures.
