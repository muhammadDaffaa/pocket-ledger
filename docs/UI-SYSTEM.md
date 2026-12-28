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

## G3 — Core components (28 Dec 2026)

New `src/components/` (not installed into any screen yet):
`primitives.tsx` (Card, Row, Pill, Bar, Segmented, Button,
EmptyState), `Sheet.tsx`, `BrandLogo.tsx`, barrel `index.ts`.
Styling is one appended `pl-` section at the end of `styles.css`,
semantic tokens only; existing rules untouched (CSS diff is
additions only). Touch targets >=44px, focus-visible ring,
tabular-nums on rows, motion 150-250ms state-only with
prefers-reduced-motion off.

- Sheet replaces native `confirm()` from G4+: role=dialog,
  aria-modal, labelledby title, focus trap, Esc/backdrop cancel,
  initial focus on Cancel, danger variant, focus returns to
  opener, body scroll lock. API: open, title, description?,
  confirmLabel, cancelLabel?, danger?, onConfirm, onCancel.
- BrandLogo maps account/obligation name to vendored logo
  (BCA, Bank Jago, GoPay, PLN, XL; case-insensitive), initial-chip
  fallback for custom accounts, fixed-size light chip readable in
  dark mode, decorative option. Assets in `src/assets/brand/`
  from idn-finlogos v2.5.2, CC BY-NC 4.0, personal use only —
  see NOTICE.md; `BRAND_LOGO_ATTRIBUTION` /
  `BrandLogoAttribution` exported for Settings/About (G7).
  If Pocket Ledger is monetised, logos must be removed or
  trademark permission obtained.

Validation G3 (Muse VM, Node v24.22.1): typecheck pass; build
pass (40 modules; components not yet imported by screens, CSS
grows by the appended section only); frontend tests 127 passed /
2 failed — the same pre-existing `settings-savings-goal`
failures as baseline, 23 new component tests pass (Sheet focus
trap/Esc/backdrop/focus-return/scroll-lock, BrandLogo mapping/
fallback/attribution, primitives). Screenshots still MISSING.

## G4 — Home on core components (28 Dec 2026)

`screens/Home.tsx` rebuilt on pl- components (Card/Row/Pill/Bar/
Segmented/Button/EmptyState + BrandLogo in account, liability and
next-due rows; initial-chip fallback for custom accounts).
Home's own markup uses no `tma-` classes. Exceptions (child cards
not owned by this gate, still tma- inside): RecurringCard,
SetupChecklist, DebtHealth/CcUtilization, ReimbursementStrip, and
the allocation/goals slots from App. Their gates: G5-G7 cleanup.
Now-unused Home tma- rules (hero/safe/collapse/grid-row/monthly)
stay in styles.css for other screens; removal is a later gate.

Order: hero -> Left today -> next-due/overdue strip ->
ReimbursementStrip -> setup -> recurring calendar -> Accounts ->
Liabilities -> Monthly -> allocation/goals. The due strip moved
above the fold (was inside RecurringCard below setup); Home now
renders it from the same overdue-first derivation and
RecurringCard hides its duplicate via new optional `hideDueStrip`
prop (default off, direct-render tests unchanged). Tap-to-pay,
mask, moral signal (green/amber-top-bar/red), safe-to-spend math
+ expandable breakdown + honest empty state (never fake Rp0),
collapse state, Monthly view state, FX/USD + reserved lines all
preserved. Left today gained a spent/basis Bar. Deslop removals:
bank/card emoji before account/liability names (BrandLogo or
initial chip replaces them); no error-preventing text removed.

Above-fold height budget, 390x844 (CSS arithmetic, screenshot
MISSING — no screenshot tool approved; phone UAT still needed):
shell top padding 12 + header 44 + content top padding 8
+ hero ~105 (padding 28 + greeting 21 + balance 36 + net-worth
line 20) + gap 10 + Left today ~98 (padding 28 + label/amount
47 + bar 23) + gap 10 + next-due strip 52 = ~339px. Fixed tab
bar ~64px leaves 780px visible; headroom ~441px. Worst-case
extras still fit: page switch 68 (dividend page only), five
hero sub-lines (reserved/USD/FX) ~108, ceilings hint ~26,
reimbursement strip ~64 — total ~605px < 780px.

Validation G4 (Muse VM, Node v24.22.1): typecheck pass; build
pass (brand SVGs now bundled); frontend tests 131 passed /
2 failed — same pre-existing `settings-savings-goal` failures,
4 new Home tests pass (hero + honest empty state, next-due strip
single + tap-to-pay, BrandLogo rows + fallback, no tma- hero/safe).
styles.css diff is additions only (pl-home section appended).

## G5 — Transactions/Add on core components (28 Dec 2026)

`AddForm.tsx` + `RecentHistory.tsx` rebuilt on pl- components
(Card/Button/Pill/Bar/EmptyState + BrandLogo in queue, impact
preview account/liability, and recent rows; initial-chip fallback
for custom accounts). Zero `tma-` classes in both files; the
Transactions tab wrapper + cancel-edit/delete buttons in App also
moved to Card/Button. New CSS is one appended pl-form/pl-recent
section (semantic tokens, inputs 16px, touch >=44px); existing
rules untouched. Type picker keeps button semantics
(aria-pressed) instead of tablist Segmented, matching existing
tests and screen-reader behavior.

Sheet replaces native `confirm()` on this screen (2 of 13):
cancel-queue in AddForm (danger, focus default Keep queue) and
delete-transaction in App `removeTx` (danger, focus default Keep;
promise resolves false on cancel so RecentHistory keeps its page,
true only after delete succeeds; toast copy and balance/allocation
revert semantics unchanged). Remaining native confirm(): 11
(budget period/category/goal in App, DividendCard, RecurringCard
x2, Reimbursement, Settings x3) — later gates.

Preserved: all tx types, category/subcategory, budget period
selector + manual lock, queue add/edit/remove/cancel/save-all
sequential idempotency + per-item results, impact preview
(total/per-account/per-liability/budget/allocation before->after,
ceiling-breach + negative warnings), confirmation card (only
Confirm save + Discard while open), edit flow, 12-digit amount
cap, optional fields empty, mask, toast with remaining balance,
Confirm-only writes. Deslop: bank/card emoji before account names
in impact rows (BrandLogo replaces them); no error-preventing
text removed. Exceptions: none inside AddForm/RecentHistory;
toast rendering still tma- (shared, later gate).

Validation G5 (Muse VM, Node v24.22.1): typecheck pass; build
pass; frontend tests 133 passed / 2 failed — same pre-existing
`settings-savings-goal` failures, 2 new G5 tests pass (cancel
queue Sheet keep/clear + focus default; delete Sheet cancel
keeps/no DELETE call, confirm deletes once). Screenshot still
MISSING; phone UAT in TEST still needed before Production.

## G6 — Budget on core components (28 Dec 2026)

`screens/Budget.tsx` rebuilt on pl- components (Card/Row/Pill/Bar/
Button/EmptyState); zero `tma-` classes in the file. Budget Cycle
collapse now uses the pl- collapse pattern (was ui-shared
Collapsible). New CSS is one appended pl-budget section (semantic
tokens, inputs >=16px, touch >=44px); existing rules untouched.
Exception: the goalsCard slot from App still renders tma- inside
(G7); toast rendering still tma- (shared, later gate).

Sheet replaces the 4 native `confirm()` in App.tsx: create period
(active/next, non-danger, confirm copy preserved), delete
category, delete savings goal, delete budget period (danger,
focus default Keep). One generic pendingAction Sheet in App.
Remaining native confirm(): 7 real calls (DividendCard,
RecurringCard x2, Reimbursement, Settings x3) — G7/G8.

Preserved: ceiling locked to exact subcategory total when any
subcategory > 0 (manual only when all zero, locked explanation
kept), budget-vs-actual always visible (summary rows + Bar,
remaining-first category rows), period selector active/planning,
categories per-period manual-open memory + auto-open, inline
ceiling/allocation edit, plan + overall draft notices, overall
limit + total-ceiling bottom-up + unallocated/over-allocated +
auto-fill, Save Budget Config (calendar/payday + anchor 1-28),
create period with copied ceilings, delete-period rejection,
mask, toasts, busy states. Deslop: none removed beyond the
active/planned marker becoming a Pill; no error-preventing text
removed.

Validation G6 (Muse VM, Node v24.22.1): typecheck pass; build
pass; frontend tests 135 passed / 2 failed — same pre-existing
`settings-savings-goal` failures, 2 new G6 tests pass (delete
period Sheet cancel = no DELETE call + focus default Keep,
confirm deletes once; create next cycle Sheet cancel = no POST,
confirm creates). Screenshot still MISSING; phone UAT in TEST
still needed before Production.

## G7 — Settings + child cards on core components (28 Dec 2026)

`Settings.tsx` rebuilt on pl- components (Card/Pill/Sheet +
BrandLogo in account/liability rows, initial-chip fallback;
bank/card emoji before names removed, deslop). Zero `tma-`
classes in Settings. BrandLogo attribution installed in a new
Settings About card (`BrandLogoAttribution`, CC BY-NC 4.0).
Remaining old child cards moved to pl- in the same gate:
RecurringCard (calendar, due strip + BrandLogo, tap-to-pay,
`hideDueStrip` unchanged), Reimbursement strip/panel/detail/
pay sheet (claim status chips now pl- via `claimStatusClass`),
SetupChecklist (Card/Pill/Bar), DebtHealth/CcUtilization,
GoalBreakdown, SavingsGoalEditor, allocation/goals slots in
App (Card/Bar; ui-shared Collapsible now Card), and toast
rendering (pl-toast, same auto-dismiss/error-sticky behavior).
New CSS is one appended G7 section (semantic tokens, inputs
>=16px, touch >=44px); existing rules untouched. Exceptions:
Shell header/tab bar and App content/tabpane layout classes
plus DividendCard remain tma- (G8).

Sheet replaces the 6 native `confirm()` in this gate: Settings
delete savings goal/account/category, RecurringCard delete
obligation + delete calendar transaction, Reimbursement
delete settlement — all danger variant, focus default on the
safe Keep/Simpan button, confirm copy preserved as Sheet
title/description. Remaining native confirm(): 1 real call
(DividendCard mark-received) — G8.

Preserved: account/category/goal CRUD incl. inactive accounts,
linked accounts multi, descriptions, reserved/active, CC
limit, wife-gift parent setting, suggestion editor, recurring
calendar navigation + paid/partial/unpaid + overdue,
reimbursement claim flow + wife visibility (no wife balance),
setup checklist states/dismissal, debt composition/utilization
display, goals progress, mask, toasts, busy states, optional
fields empty. Deslop: bank/card emoji in Settings account rows
(BrandLogo replaces them); no error-preventing text removed.

Validation G7 (Muse VM, Node v24.22.1): typecheck pass; build
pass; frontend tests 137 passed / 2 failed — the same
pre-existing `settings-savings-goal` failures as baseline
(investigated: unchanged, still the linked-account breakdown
text expectations; assertions not weakened), 2 new G7 tests
pass (delete account Sheet cancel = no DELETE + focus default
Keep, confirm deletes once, attribution visible; delete
recurring obligation Sheet cancel/confirm). Existing tests
updated only for markup queries (pl- selectors, Sheet click
instead of confirm stub). Screenshot still MISSING; phone UAT
in TEST still needed before Production.

## G8 — Perjalanan + Shell on core components (28 Dec 2026)

`DividendCard.tsx` (Perjalanan) rebuilt on pl- components
(Card/Pill/Bar/Button/Sheet; Card gained optional `ariaLabel`),
`Shell.tsx` header/tab bar/page switch rebuilt on pl- classes
(environment badge, mask + theme toggles, center Add,
Ledger|Perjalanan switch, safe-area padding, touch >=44px all
preserved), and App layout classes moved to `pl-content` /
`pl-tabpane` / `pl-page-back`. New CSS is one appended G8
section porting the effective tma- values to semantic tokens.

Sheet replaces the last native `confirm()` (mark dividend
received, non-danger, focus default Batal, copy preserved:
note-only, balance unchanged, money still recorded via intake).
**Native `confirm()` in the Mini App: 0** (13 at baseline).

Dead-code cleanup (only gate allowed to delete CSS): every
`tma-` class was grepped against all `.tsx` — zero usages left
(no dynamic construction either; styles.css is Mini App only).
Removed 502 style rules whose selectors were all dead `tma-`,
trimmed dead selectors from 7 mixed rules (live selectors kept,
e.g. `body { transition: none; }`, global focus ring,
touch-action), removed 8 now-empty `@media` blocks and 6
unreferenced `tma-` keyframes. styles.css 1,985 lines at G7 -> 1,106 after
G8 section + cleanup. Kept, with reason: `--tma-*` token
aliases (still referenced by `:root`/`body`/focus ring and
locked by tokens.test.ts), standalone `.chip-*` rules (not
`tma-` rules; out of this gate's deletion scope), global
element rules, and orphan section comments (history).

Preserved: hero = verified RECEIVED only (journey total +
Diterima YTD; EXPECTED/ESTIMATE never added in), IDR/USD
separated with no mixing without labelled verified FX,
mask-aware amounts, wife still sees the switch/page (no
Alex-only change), cumulative chart + value/delta labels,
milestones, expected/next list, draft -> Review -> Confirm
entry, idempotent mark-received, target progress, ESTIMATE
label with inputs, yield MISSING honest, savings buckets,
holdings viz, toasts. Deslop: none (copy unchanged; TEST
DUMMY badge is now a warn Pill, same text).

Validation G8 (Muse VM, Node v24.22.1): typecheck pass; build
pass (CSS bundle 37.33 kB, gzip 6.87 kB); frontend tests 139
passed / 2 failed — the same pre-existing
`settings-savings-goal` failures as baseline, 2 new G8 tests
pass (hero RECEIVED-only + no tma- classes rendered;
mark-received Sheet cancel = no call + focus default Batal,
confirm = one POST). Grep proof: real `confirm(` calls 0;
`tma-` in non-test `.tsx` 0. Screenshot still MISSING; phone
UAT in TEST still needed before Production.

## Gate summary G0–G8

| Gate | Scope | Tests (pass/fail) | confirm() left |
|---|---|---|---|
| G0 | Audit confirmation | 104/2 baseline | 13 |
| G1 | Token consolidation, zero visual diff | 104/2 | 13 |
| G2 | Split App.tsx 1,374 -> 676 | 104/2 | 13 |
| G3 | Core components + BrandLogo (not installed) | 127/2 | 13 |
| G4 | Home + BrandLogo rows | 131/2 | 13 |
| G5 | Transactions/Add + Sheet x2 | 133/2 | 11 |
| G6 | Budget + Sheet x4 | 135/2 | 7 |
| G7 | Settings + child cards + Sheet x6, attribution | 137/2 | 1 |
| G8 | Perjalanan + Shell + Sheet x1, dead tma- cleanup | 139/2 | 0 |

The 2 failures are pre-existing `settings-savings-goal`
(reproduce on baseline `9fdcd3b`); no gate added failures.
Remaining before Production: phone UAT in TEST (visuals never
rendered on a real phone; screenshots MISSING until a tool is
approved or manual TEST shots are taken), owner decisions on
general UI icons (emoji vs SVG set) and Mini App vs Web
typography, then DEVTEST -> UAT -> explicit owner go.

## Logo expansion (post-G8, Alex UAT finding 28 Dec 2026)

- Vendored taf.svg + xl.svg from idn-finlogos (CC BY-NC 4.0,
  NOTICE.md updated). Mapping order: xl satu/home -> XL Satu,
  taf/toyota astra/cicilan mobil/car debt -> TAF, xl -> XL.
- Ajaib/Stockbit logos: brands' own apple-touch-icon assets from
  official sites (ajaib.co.id, web-assets.stockbit.com), fetched
  28 Dec 2026, source recorded in NOTICE.md; matched via account
  description. No Google Images scraping (licence unclear).
  Sucorinvest: official site unreachable, skipped (MISSING).
- Non-brand accounts: two-letter monogram or original stroke
  glyph (cash/leaf/chart/coin) on deterministic fixed-color chip,
  white text contrast 4.86-9.51:1 across the palette.

## RYUX QA gate (adopted 28 Dec 2026, Alex approved adopt+fix)

- Source: RYUX design intelligence, github.com/ryuxdsgn/design-intelligence,
  MIT licence. Scanner is a QA tool only: no runtime dependency, the
  skill is not installed raw into this repo.
- Run on every UI change, from `features/telegram/`:
  `npx @ryuxdsgn/design-intelligence scan src`
- Baseline 28 Dec 2026: 72 files, 2 fail, 58 warn.
  After material fixes: 72 files, 1 fail, 49 warn.
- Fixed (real findings): editor dialogs (account/category/goal/
  suggestion) now share Sheet modal behavior via `EditorSheet`
  (Esc, focus trap, scroll lock, focus return; RX-A11Y-03);
  11px badge/pill text raised to 12px (RX-A11Y-02); recurring
  loading gets `aria-busy` + `role="status"` (RX-IX-02);
  reduced-transparency/contrast solid-surface fallback added
  (RX-UI-35, tab bar was already solid, so partly false positive);
  amount-cap copy now `Rp999.999.999.999` (RX-CD-02 fail);
  fixed width/height stripped from vendored xl/taf SVG roots
  (RX-UI-19).
- Accepted noise, with reasons: the remaining 1 fail is a test
  fixture regex matching the public FX label `USD/IDR 18.420`
  (setup-mask.test.tsx), not user copy; test-file Rp-format
  warnings (fixtures assert exact rendered strings); middle-dot
  copy joins (established Pocket Ledger copy style); taf.svg
  embedded raster (vendored brand asset, CC BY-NC, cannot redraw
  a trademark as vector).
- Design debt, recorded not fixed: one-off colors in
  DebtHealth/Home/BrandLogo chip palette, 11 font sizes and 10
  corner radii vs a 5-7 step type scale / ~3 radii, motion L2
  enter/exit offers on collapsibles, eslint-disable reasons.
  Tackle only with a dedicated token-consolidation pass + UAT.

## Design System V2 — Phase 1 foundation (28 Dec 2026)

Branch `feature/ui-ux-v2` from Production `65b7853`, Alex approved
after Phase 0 audit. Foundation only: no per-screen redesign, no
business logic, no new dependency/font. Direction: Calm Premium
Finance, sage/mint/forest identity preserved.

Tokens (single block, top of styles.css):
- Type: `--text-micro .6875rem` (data labels only: calendar/chart),
  xs .75, sm .875, base .9375, md 1 (inputs, iOS zoom guard),
  lg 1.125, xl 1.5 (hero/safe-to-spend), display 1.75 (dividend
  hero). Financial values tabular-nums as before. Mapping: every
  former size snapped to nearest step (26 distinct -> 8).
- Spacing: `--space-1..6` = 4/8/12/16/20/24px, applied across
  pl- primitives, shell, cards, rows, sheets, forms where the
  value was already on-scale (10/14/18px one-offs remain for
  Phase 2 screen passes).
- Radius: `--radius-sm 8 / md 12 / lg 16 / xl 24 / pill 999`
  (10 values + composites -> 4 + pill + 50% circles).
- Elevation: `--shadow-card` (subtler than before),
  `--shadow-raised`; `--focus-ring: var(--accent)` single ring
  via the global focus-visible rule.
- Motion: `--motion-fast 120ms / base 160ms / slow 200ms`,
  `--ease-out`; press feedback scale(.98) consistent on
  Button/Row-button/Icon-button; reduced-motion consolidated
  into one block (7 duplicate blocks removed).
- Color: one-off hex moved to data-palette tokens `--debt-*`
  (11) and `--chart-*` (4), same values both themes, graphical
  use only. BrandLogo chip palette stays a documented data
  palette in code (white text 4.86-9.51:1). Text contrast
  unchanged: light text 16.75:1, muted 8.32:1 on white; dark
  14.75:1 / 10.17:1 on surface; primary button 9.51 light /
  5.48 dark. Debt bar colors vs surface: >=3:1 graphical both
  themes except tone-warn on white 2.26:1 (pre-existing value,
  bar only, revisit Phase 2).
- Cleanup: legacy `--tma-*`/`--card`/`--sage*` aliases removed
  (zero references after migration), 8 orphan `.chip-*` rules
  removed (zero markup references). Grep proof in Phase 1 log.

Phase 1 log (Muse VM, Node v24.22.1):
- Before -> after: font sizes 26 -> 8, radii 10 -> 4+pill,
  tsx hex outside BrandLogo palette 16 -> 0, CSS hex only in
  token block, RYUX 67 files 1 fail (accepted fixture) / 49 warn
  -> 1 fail / 44 warn, material zero.
- Bundle: JS 402.43 kB gzip 118.05 kB (budget <=120), CSS
  38.67 kB gzip 6.98 kB (budget <=40; var() verbosity offset by
  deduped reduced-motion/focus rules).
- Typecheck pass, build pass, frontend tests 151 passed
  (150 baseline + 1 new token-scale contract), 0 failed.
- Home height budget 390x844 arithmetic: hero unchanged,
  safe amount 1.4->1.5rem and sub-lines .8125->.875rem add
  ~4px; ~343px normal / ~609px worst-case of 780px visible.
- Visual result UNVERIFIED: no screenshot (TEST not deployed),
  phone UAT still required before any Production consideration.

## UI/UX V2 Phase 2 — primary screens (28 Dec 2026)

Alex UAT Phase 1 in TEST: ok, approved Phase 2. Scope Home, Add,
Budget, Transactions only; Settings/Perjalanan stay Phase 3. No
business logic, no new dependency, Confirm-only unchanged.

- Home: "Available balance" eyebrow label, liquid at display
  size, Left-today sub-line states per-day basis (or over-budget),
  next-due strip 56px, press feedback on due/collapse/safe heads,
  Monthly empty state gains a hint. Height budget arithmetic
  390x844: ~395px normal / ~660px worst-case of 780px visible
  (hero label + safe sub-line added, still above the fold).
- Add: type picker 2x2 grid (44px+ targets, no squeezed labels),
  amount input 60px/text-lg, impact preview before muted ->
  after emphasised (total/account/liability/budget), confirm
  card accent border + 54px confirm, sticky save 54px with
  raised shadow and surface fade so keyboard/scroll never hides
  the action. No shortcut bypasses Confirm.
- Budget: Remaining at text-lg, status pill Healthy /
  Approaching ceiling (>=80%) / Exceeded with actual-of-basis
  text, warn-tone bar at >=80% (text label too, never color
  alone), per-category approaching label.
- Transactions: rows grouped under one date heading per date,
  type word (Income/Expense/Transfer/Repay) in the sub-line so
  distinction is not color/emoji alone, tap-to-edit affordance
  explicit, tabular amounts, 48px rows.
- Spacing one-offs (10/14/18px) resolved to tokens on these
  screens and shared primitives; duplicate field/collapse-action/
  segmented rules deduped to stay inside the CSS budget.
- Contrast computed for changed pairs: lime label on forest
  7.42:1 / forest-deep 10.6:1, warn pill 5.22 light / 10.3 dark,
  pos pill 5.51 / 9.17, muted 8.32 / 10.17 — all >=4.5:1.
- Validation (Node v24.22.1): typecheck pass, build pass,
  JS 404.25 kB gzip 118.42 kB (budget <=120), CSS 39.99 kB
  gzip 7.27 kB (budget <=40), tests 152 passed / 0 failed
  (151 + 1 new date-grouping/type-word test), RYUX 67 files
  1 fail (accepted fixture) / 44 warn, material zero.
- Visual result UNVERIFIED until Alex phone UAT in TEST;
  screenshot still MISSING (no screenshot tool approved).

## UI/UX V2 Phase 3 — secondary screens (28 Dec 2026)

Alex UAT Phase 2 in TEST: ok, approved Phase 3. Scope Settings,
Perjalanan, bottom nav/Shell, Sheet/EditorSheet, states. No
business logic, no new dependency; RECEIVED-only hero, IDR/USD
separation, expected labels, idempotent mark-received, wife
visibility, mask, environment badge, attribution, CRUD and
Confirm-only, sheet focus trap/Esc/safe default all preserved.

- Settings: empty states now name the next action (accounts,
  categories, goals); grouping/badges unchanged, sensitive
  details stay masked as before.
- Perjalanan: hero labelled "Received · Diterima YTD (verified)",
  Expected stat gains "belum diterima" sub-label, next-dividend
  rows carry a warn "Expected" pill (text, not color alone),
  empty schedule hints the draft action below.
- Nav: active tab bolder with icon scale-up (motion token,
  reduced-motion covered by global rule), page-switch spacing
  tokenised, center Add unchanged.
- Sheets: action buttons 52px; presentation/safe-area/busy
  behaviour unchanged.
- States: loading/error block centered with gap, error state
  bordered card with existing Retry; aria-busy/status/role
  unchanged.
- CSS budget held by dedupe: global font:inherit for
  button/input/select/textarea replaces 30 per-rule copies,
  tabular-nums rules merged; secondary spacing one-offs
  (10/14px margins) snapped to space tokens.
- Contrast: changed pairs reuse Phase 2 computed values
  (warn pill 5.22 light / 10.3 dark, muted 8.32 / 10.17).
- Validation (Node v24.22.1): typecheck pass, build pass,
  JS 404.57 kB gzip 118.52 kB (budget <=120), CSS 39.92 kB
  gzip 7.31 kB (budget <=40), tests 152 passed / 0 failed,
  RYUX 67 files 1 fail (accepted fixture) / 44 warn,
  material zero.
- Visual result UNVERIFIED until Alex phone UAT in TEST;
  screenshot still MISSING.

## UI/UX V2 Phase 4 — performance & accessibility (28 Dec 2026)

Alex UAT Phase 3 in TEST: ok, approved Phase 4.

- Code-split: Settings and Perjalanan (DividendCard) are
  React.lazy chunks with aria-busy Suspense fallback, prefetched
  on requestIdleCallback (setTimeout fallback) so navigation
  stays instant. Initial JS 404.57 kB gzip 118.52 kB ->
  367.50 kB gzip 110.98 kB; lazy chunks Settings 25.26 kB
  gzip 6.15 kB, DividendCard 14.52 kB gzip 4.31 kB.
- taf.svg 32,634 -> 16,923 bytes (embedded PNGs halved +
  128-color quantise; display size unchanged). Official
  taf.co.id square icon not retrievable (SPA fallback,
  favicon 16x16 only); NOTICE updated, licence unchanged.
- Re-render audit: lists are paged (RecentHistory page size 5),
  Add impact already useMemo, toast callbacks useCallback;
  no React.memo added — no proven hotspot, memo would be
  indiscriminate at this scale. App state stays central.
- BrandLogo img decoding=async. CSS unchanged 39.92 kB.
- A11y audit: contrast computed light/dark — text/bg
  15.42/16.86, muted/surface 8.32/10.17, primary button
  8.76/5.48, pos 5.51/9.17, neg 5.61/6.40, warn 5.22/10.30,
  text-accent 7.70/10.07, lime/forest 7.42 — all >=4.5:1.
  Touch: interactive targets >=44px (pills/chips 24px are
  non-interactive labels; 22px checkbox sits in a >=44px
  label row). Focus ring token, sheet trap/Esc/focus-return,
  reduced-motion/transparency rules verified by grep/tests.
  No material a11y defect found; no fix needed.
- Performance vs Phase 0 baseline: initial JS gzip
  118.07 -> 110.98 kB (-6.0%), CSS 37.50 -> 39.92 kB
  (budget <=40), dist total ~498 kB, deps React only.
- Validation (Node v24.22.1): typecheck pass, build pass,
  tests 152/0, RYUX 67 files 1 fail (accepted fixture) /
  44 warn, material zero.
- UNVERIFIED: lazy navigation feel + taf logo sharpness
  until Alex phone UAT in TEST; screenshot MISSING.

## UI/UX V2 Phase 5 — final QA & handover (28 Dec 2026)

Alex UAT Phase 4 in TEST: ok, approved Phase 5.

- Fresh QA (Node v24.22.1): typecheck pass, build pass,
  suite 152/0, RYUX 67 files 1 fail (accepted fixture) /
  44 warn material zero. Grep gates: real confirm( 0,
  tma- markup 0, tsx hex only BrandLogo chip palette,
  deps react only.
- Bundle vs Phase 0: initial JS gzip 118.07 -> 110.98 kB,
  CSS 37.50 -> 39.92 kB, dist 497,866 B. Lazy Settings
  gzip 6.15 kB, Perjalanan 4.31 kB.
- Diff vs 65b7853: 17 files +633/-478, Mini App UI +
  brand asset + tests + docs only; no backend or
  business-logic file changed.
- DoD: all PASS except TEST screenshots MISSING
  (Playwright not approved). Handover EN document
  delivered to owner with rollback + Production go
  procedure (not executed; Production still 65b7853).

## V2.2 Phase D — Insights charts (28 Dec 2026)

Lazy Insights page from a Home entry card (5-tab pattern unchanged,
Back to Home), hand-rolled SVG/CSS, no new deps. Five charts: cash
flow trend line (7D/30D/3M/6M/12M), expense breakdown bars, budget
utilization, monthly trend area/line, savings progress (no history:
goal balances are not snapshotted, stated in UI). MoM insight gated
at >=3 full months with data. Additive read-only backend endpoint
`GET /api/miniapp/insights/cashflow` (transfers never income/expense);
Production needs a backend deploy for non-6m periods, 6m seeds from
the summary payload. Spec: `docs/V2.2_CHART_SPECIFICATION.md`.
Initial JS 111.23 -> 111.56 kB gzip; lazy Insights 4.48 kB gzip
+ 0.70 kB CSS gzip; initial CSS unchanged.

## V2.2 Phase E — Diagrams (28 Dec 2026)

Three flow diagrams at the top of lazy Insights (household
financial flow, monthly cash flow, budget allocation) plus a
compact architecture expandable in Settings > About (lazy
Settings chunk). Hand-rolled CSS nodes + SVG arrows, vertical
mobile flow, ordered-list semantics, `<details>` text version
per diagram, mask-aware amounts, honest empty/MISSING states.
Household scopes labelled per node (not one equation);
allocation buckets mirror Home and are never subtracted from
available twice. Monthly transfers are a separate node, never
income/expense; the transfer split uses one additive read-only
endpoint `GET /api/miniapp/insights/monthly-flow` (flagged,
tested; exact residual reconciles opening to closing). Older
backends fall back to summary snapshots with transfers MISSING.
Spec: `docs/V2.2_DIAGRAM_SPECIFICATION.md` (mermaid for all
four diagrams, auth boundary explicit).
Initial JS 111.56 -> 111.61 kB gzip, initial CSS unchanged;
lazy Insights gzip 4.48 -> 7.48 kB, Settings gzip 7.08 kB.
Suite 177/0, typecheck/build pass, RYUX 77 files 1 accepted
fail / 47 warn material zero. TEST only; Production untouched.

## V2.2 Phase F+G — Polish, QA & handover (28 Dec 2026)

Phase F (small fixes only, no logic): chart-warn/marker darkened
for light graphical contrast (both themes >=3:1), warn pill gets
`--surface-warn` token both themes, Insights/architecture lazy
CSS font sizes tokenised to `--text-sm`, Insights bar radius
pill, header icon-toggle glyph aligned to tab icon,
`summary:focus-visible` added to the global focus ring. CSS
dedupe by inheritance/defaults only (tabular-nums +
overflow-wrap:anywhere once on body, cursor:pointer as
button/summary default): initial CSS 42.23 -> 39.97 kB
(39,974 B, back under the 40 kB budget; gzip 7.66 kB).
Phase G fresh QA: typecheck/build pass, suite 177/0, RYUX
77 files 1 accepted fail / 47 warn material zero, backend
insights endpoint tests 6/6. Bundle vs V2: initial JS gzip
110.98 -> 111.61 kB, initial CSS 39,923 -> 39,974 B, dist
497,866 -> 532,324 B (lazy Insights/Settings growth).
Handover: `docs/V2.2_HANDOVER.md` (acceptance checklist,
responsive arithmetic, rollback, Production recommendation:
UAT first, frontend+backend together; frontend-only degrades
honestly). Screenshots MISSING; owner phone UAT pending.
TEST only; Production untouched.

## V2.3 Phase 2 — Typography foundation + Playwright (28 Dec 2026)

Branch `feature/ui-ux-v2.3` from Production `7bc10bb`. TEST only;
Production untouched. Fixes Phase 0 finding #1 (Inter named, never
loaded): the Mini App now self-hosts Plus Jakarta Sans.

- Font, verified at source: official `google/fonts`
  `ofl/plusjakartasans/PlusJakartaSans[wght].ttf` (upstream
  github.com/tokotype/PlusJakartaSans, designer Gumpita Rahayu /
  Tokotype), SIL OFL 1.1, no Reserved Font Name; copyright line
  "Copyright 2020 The Plus Jakarta Sans Project Authors". Variable
  wght 200-800 (named 200/300/400/500/600/700/800), GSUB `tnum`
  present. Latin subset made locally with fontTools keeping
  tnum/pnum/liga/kern/ccmp/locl/case: tabular digits all 600 units
  (proportional default digits are not tabular, so the global
  `tabular-nums` matters). Shipped asset
  `plus-jakarta-sans-latin-wght-normal.woff2` = 25,044 B
  (sha256 c0895618...), `@font-face` font-weight 200 800,
  font-display swap, unicode-range = the subset, preload in
  index.html, fallback system-ui stack via `--font-sans`. No font
  CDN. OFL text in `src/assets/fonts/PlusJakartaSans-OFL.txt` and
  shipped at `/miniapp/plus-jakarta-sans-OFL.txt`.
- Tokens: `--weight-regular/semibold/bold/extrabold`
  (400/600/700/800) and `--leading-tight/snug/normal/relaxed`
  (1.15/1.35/1.45/1.5) replace literal weight/leading values in
  styles.css + lazy CSS; stray `font-weight:650` -> semibold.
  PJS space advance is narrow (170/1000em), so body gets
  `--word-spacing: .03em`. `font-synthesis: none`.
- Playwright security review: official `playwright` npm package
  (Microsoft maintainers, Apache-2.0, playwright.dev), pinned
  1.66.1 as a devDependency only — runtime dependencies unchanged
  (React only), nothing Playwright in the bundle. Browser binary
  (Chromium for Testing, ~208 MiB) downloads on explicit
  `npx playwright install chromium` into the local cache, never on
  the Pi/Production. Harness `features/telegram/scripts/
  screenshots.mjs` (`npm run screenshots`) intercepts every
  `/api/miniapp/*` call with TEST dummy data and asserts the TEST
  badge before shooting, so screenshots cannot contain production
  data. Before/after at 390 + 320 (Home/Budget/Add/Transactions/
  Settings) captured against the local preview of the built dist;
  TEST-live phone UAT still required (auth initData cannot be
  faked against the real TEST API, by design).
- Validation (Node v24.22.1): typecheck pass, build pass, suite
  177/0 (175 baseline + 2 typography contract tests), RYUX 77 files
  1 accepted fixture fail / 47 warn, material zero (same as V2.2).
  Bundle vs V2.2 baseline: initial JS gzip 110.05 -> 110.05 kB
  (unchanged), initial CSS 37,617 -> 39,338 B (gzip 7.30 -> 7.69
  kB; @font-face + var() token references), font asset 25,044 B
  counted separately, cached by hashed filename.

## V3.2 chart + debt upgrade (28 Dec 2026, TEST only)

- Stacked monthly bars (rounded segments, dashed axes, summary
  strip, compact legend, tap tooltip, data table; no text inside
  segments, month labels thin out, legend one column on phones,
  names ellipsize while values never wrap — QA at 320 + 390,
  overflow zero): Insights monthly expense by parent category
  (top 5 + Other), Journey monthly received stacked by ticker
  (top 5 + Other, RECEIVED only, yield on cost MISSING until a
  verified per-ticker cost basis exists), Budget + Insights
  category-allocation stacked bar by ceiling share.
- Debt: CC utilization % right with remaining | limit footer
  split, DSR bar on a 0-50% scale with the existing 30% healthy
  / 40% watch markers, whole-debt composition stacked bar,
  installment schedule, payoff projection only as labelled
  ESTIMATE from recorded balance/installment excluding
  interest/fees (rate not recorded), stat cards with status
  pills. English copy; Confirm-only and IDR/USD separation
  untouched.
- Backend (additive, read-only, no schema/write change):
  `GET /api/miniapp/insights/expense-by-category?months=12`
  (EXPENSE items only, parent-category rollup, transfers
  excluded) and journey monthly `segments` + `tickers` in the
  dividend summary. Production needs a backend deploy before
  these work there; the UI errors honestly until then.

## Row squeeze fix + DESIGN.md adoption (28 Dec 2026)
- Phone UAT defect: Settings/Home row labels collapsed to one
  letter per line (`overflow-wrap:anywhere` + label min-width:0
  squeezed by amount/actions). Fix: body break-word, rows wrap,
  label flex 1 1 140px min 120px, amount wraps under instead.
- Adopted technique (MIT sources, original implementation):
  root `DESIGN.md` as agent design reference, anti-slop +
  320/390 screenshot gate, finance UX rules subset. See DESIGN.md.
