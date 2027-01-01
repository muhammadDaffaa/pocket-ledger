# Pocket Ledger — UI/UX screenshot evidence

All screenshots in this folder use **TEST dummy data only** (TEST badge /
TEST Dummy). No production balances or personal figures are included.
Current capture intercepts every `/api/miniapp/*` call in the dev-only
harness (`features/telegram/scripts/screenshots-quiet-wealth.mjs`), so a
screenshot cannot contain production data.

## Current — 01 Jan 2027

`2027-01-01-current/light/` and `2027-01-01-current/dark/` — 20 surfaces
each at 390px, captured from the production branch build
(`feature/telegram-miniapp`): Home, Home tooltip, Home accounts,
Analytics (+ selected tooltip, burn), Transactions, Add, Budget,
Budget debt & goals, Perjalanan (+ scroll, holdings), Accounts &
settings, Settings (+ scroll), Budget categories (+ open states).
Overflow check: OK on every surface, light and dark.

Note: the Analytics captures show the W4 tooltip state left open by the
harness interaction; that is the tooltip evidence, not a layout defect.

## Archive — UI evolution

- `archive/v2.3-2026-12-28/` — V2.3 before/after, 390px.
- `archive/v3-2026-12-28/` — V3 before/after, 390px.
- `archive/rebuild-v3-2026-12-30/` — rebuild v3 English surfaces, 390px.
- `archive/quiet-wealth-pixel-clone-2026-12-30/` — Quiet Wealth
  pixel-clone iteration, 390px light/dark.
- `screenshots-light/`, `screenshots-dark/`, contact sheets — earlier
  sanitized set (30 Dec 2026).

## Local inventory (deletion proposal — NOT deleted)

Local screenshot stock found 01 Jan 2027, pending owner confirmation
naming each item before any deletion:

| Location | Files | Size |
|---|---:|---:|
| `your_files/pocket-ledger/` (all subfolders) | 448 | ~105 MB |
| `your_files/pocket-ledger-rebuild-v3/` | 34 | ~4.5 MB |
| `your_files/pocket-ledger-rowfix/` | 3 | ~0.4 MB |
| `your_files/pocket-ledger-uiux/` | 3 | ~0.5 MB |
| `pocket-ledger-work/shots/` | 130 | ~19.7 MB |

Not uploaded: monthly-evaluation infographic and reference/mockup
images (personal figures / third-party reference), zip bundles
(duplicates of the sets above), 320/360px variants, and QA iteration
folders (pressed/rowfix/trend-qa/v23-header-fix/quiet-wealth-colorful/
reference-match) — curated 390px evidence above is the canonical set.
