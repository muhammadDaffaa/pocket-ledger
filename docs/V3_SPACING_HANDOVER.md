# Pocket Ledger UI/UX V3 — Spacing/Alignment (28 Dec 2026)

Branch `feature/ui-ux-v3` from `origin/feature/telegram-miniapp`
`b0b48b2`. TEST only; Production untouched. CSS + dev harness only:
no data, write-path, Confirm-only, or copy changes. Technique
references were audited by the parent (scanability/density,
chosen-not-default tokens, contrast/focus/reduced-motion floor,
press-feedback restraint); implementation is original, no
third-party code or text copied, nothing installed.

## Audit (before)

Spacing literals in `styles.css` padding/margin/gap: 10px x33,
6px x24, 2px x17, 14px x5, 18px x3, 3/7px x2, 1/9/11px x1, plus
rem one-offs (.65/.45/.7/.6/.3/.2rem). Card pad 14 (12 at
<=380px), hero pad 18 (16 at <=380px), shell gutter 12, header
icon buttons 40px (below the 44px touch floor). Card margin
10px + pane gap 8px double-spaced some sections: measured Home
section gaps at 390px were [8, 8, 18, 8, 8, 8, 8]. The shell
grid's implicit auto column sized to max-content and burst the
gutter at 320px (measured card right edge 319.67 in a 305px
layout width).

## System (after)

- 4pt scale completed (`--space-7` 28, `--space-8` 32) plus
  semantic tokens: `--gutter` 16, `--pad-card` 16, `--pad-hero`
  16, `--pad-panel` 12, `--gap-section` 12, `--gap-row` 12,
  `--row-pad-y` 8. Every padding/margin/gap declaration in
  `styles.css`/`insights.css` now uses tokens; zero off-grid
  literals (guarded by `density.test.ts`).
- Parent gap owns section spacing; cards carry no outer margin,
  so stacked sections cannot double-space. Card/hero pad is 16
  at every width (the <=380px shrink is removed), so every
  content edge lines up. Nested panels pad 12.
- Shell grid column is `minmax(0, 1fr)` (gutter burst fixed).
  At <=360px the gutter steps to 12, card pad stays 16, the env
  badge drops its icon, and pills slim so the title and collapse
  titles do not truncate at 320px.
- Centering: pills/badges/actions are inline-flex centered with
  line-height 1.2; icon buttons, segmented and page-switch
  buttons, empty state, and tab icons are grid place-items
  center; buttons are inline-flex centered. Rows: fixed 28px
  leading box, label/sub gap 4, value right-aligned tabular.
  Header icon buttons 44px; header height 48.
- Motion unchanged (120-200ms tokens, press scale, reduced
  motion, focus ring, contrast tokens untouched).

## Pixel evidence (Playwright, TEST dummy, `scripts/spacing-measure.mjs`)

| Metric | Before 390 | After 390 | Before 320 | After 320 |
|---|---|---|---|---|
| Shell gutter | 12 | 16 | 12 | 12 (<=360 step) |
| Card pad | 14 | 16 | 12 | 16 |
| Hero pad | 18 | 16 | 16 | 16 |
| Home section gaps | 8,8,18,8,8,8,8 | 12 x7 | 8,8,18,8,8,8,8 | 12 x7 |
| Card left/right | 12/363 | 16/359 | 12/299.67 | 12/293 |
| Header height / centers Y | 44 / all 34 | 48 / all 36 | 44 / all 34 | 48 / all 36 |
| Header icon buttons | 40x40 | 44x44 | 40x40 | 44x44 |
| Tab icon/label center dx | <=0.01 | <=0.01 | 0 | <=0.01 |
| Tabbar padding | 8/10/6 | 8/8/8 | 8/6/6 | 8/8/8 |

Screenshots (Home/Budget/Add/Transactions/Settings/Insights,
390+320, before/after, overflow OK, TEST badge asserted):
owner copies in `~/workspace/your_files/pocket-ledger/v3-screenshots/`.

## QA

- Build pass (tsc + vite); frontend suite 184/184 (39 files;
  181 baseline + 3 new V3 spacing tests).
- Initial JS 365.66 kB / gzip 110.64 kB (unchanged); initial CSS
  gzip ~8 kB. Plus Jakarta Sans, English copy, Confirm-only
  unchanged.
- RYUX scan: 80 files, 1 fail / 48 warn, material zero; the fail
  is the accepted test-fixture regex, no CSS findings.

## Limitations

- Screenshots/measurements use intercepted TEST dummy data in
  desktop Chromium (15px scrollbar gutter); real Telegram
  webview rendering is UNVERIFIED until owner phone UAT on TEST.
- Pill text center offset measures -0.7px (font-metric optical
  residue, subpixel); left on-grid rather than nudged off-grid.
