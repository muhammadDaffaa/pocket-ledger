# Pocket Ledger — DESIGN.md

Single design reference for agents building Pocket Ledger UI.
Read before any UI change; `docs/UI-SYSTEM.md` holds history/QA gates.
Technique references (MIT, technique only, no copied text/assets):
VoltAgent/awesome-design-md (format), Leonxlnx/taste-skill
(anti-slop + browser gate), nextlevelbuilder/ui-ux-pro-max-skill
(finance UX rules subset).

## Identity
Calm premium finance. Sage/mint/forest (`--forest #174e43`),
paper surfaces, system font (UI v2, 29 Dec 2026; webfont removed), tabular
digits. English copy; stored user data names stay as entered.
Phone-first 390×844, works 320–1440, light + dark parity.

## Tokens (source: features/telegram/src/styles.css :root)
- Spacing 4pt: `--space-1..6` (4/8/12/16/20/24). Gutter 16,
  card pad 16 all widths, section gap 12 uniform, parent gap
  owns rhythm (no card margin + gap double-space).
- Type: 8-step scale `--text-xs..3xl`, body 15px, inputs 16px
  (iOS zoom guard), helper ≥12px.
- Radius sm/md/lg/xl/pill = 8/12/16/20/999. Motion 120–200ms,
  press scale(.98), respect prefers-reduced-motion.
- Semantic tokens only in components; no new hex, no new dated
  `:root` overrides.

## Row rules (hard, from 28 Dec 2026 phone UAT defect)
- Label `flex:1 1 140px; min-width:120px`; amount/actions never
  squeeze label below readable width — row wraps instead.
- Never `overflow-wrap:anywhere` / `break-all` on labels
  (one-letter-per-line defect). `break-word` only.
- Amount right-aligned tabular, may wrap under label on narrow.
- Edit/delete icon buttons 44×44, `flex:none`.
- Wording never overlaps: legend/summary wrap or ellipsis with
  values intact; QA screenshots at 320 AND 390.

## Finance UX rules
- Confirm-only writes; draft shows impact before→after.
- Numbers never invented; empty = honest empty/MISSING, not Rp0.
- IDR/USD separate; no FX estimate in Mini App (actual broker figures only).
- Dividends: RECEIVED only in heroes; expected labelled.
- Debt: utilization % right, footer remaining | limit, DSR with
  30/40% markers, payoff only labelled ESTIMATE.
- Transfers never counted as income/expense.
- Contrast ≥4.5:1 both themes; touch ≥44px; focus-visible ring.

## Do / Don't
- Do: one component system (`pl-`), tinted hero + footer split,
  summary strip above charts, stacked bars with legend below.
- Don't: restyle old components, mix old/new UI, emoji as
  primary nav icons, wide wordmarks in square chips, generic
  AI gradient/slideshow look, text inside chart segments.

## Gate before deploy
Typecheck + suite + build + RYUX material zero + Playwright
dummy screenshots 320/390 all touched screens, zero overflow,
zero vertical/overlapping text. Valid once → Production.

## Pressed / selected affordance

Every button, tab, segmented option, chip and card expander shows its pressed/selected state with an inset square ring (`--press-ring`) plus a fill change — never color alone. Selected = `aria-pressed`/`aria-selected`/`.on`; expanded card heads get a left accent bar + tint. Visible in light and dark.

## Design pilot (30 Dec 2026, Alex GO)
- Icons: Lucide (ISC) named imports only, via `components/icons.tsx`
  Icon/IconName API; no emoji as UI icons (category emoji = user data).
- Visual critic: Impeccable TEST pinned/offline only, never auto-activate
  alongside other design skills; findings are proposals, not auto-fixes.
- Quality: Playwright dummy screenshots 320/390 light+dark + Lighthouse
  dev-only baseline (lab signal, never sole UX proof). Regression fail:
  initial JS gzip +>10KB unapproved, overflow 320/390, touch <44px,
  body contrast <4.5:1, reduced-motion broken.
- DESIGN.md is governance; CSS variables in design-tokens.css are the
  executable token truth. Forest token value lives there, not here.

## Quiet Wealth (30 Dec 2026, Alex SETUJU, current)
Supersedes rebuild v3 identity. Deep Pine #183B32, Jade #A8C5B1,
Warm Ivory #F5F2EA, Amber #B98751; dark bg #101613 surface #18211C
accent-text #7FB69E. Plus Jakarta Sans self-hosted variable.
Tabs Home | Transactions | + Add (pine circle) | Budget | Perjalanan.
Analytics is a detail view via See details (Flow, savings rate,
expense donut, category/account burn rate, custom range).
Debt & goals segmented inside Budget. Accounts compact on Home,
full accounts/settings behind header gear. English copy (Perjalanan
label kept), SVG icons no emoji, touch min 44px.
Theme System (Telegram colorScheme) | Light | Dark. Motion: tab
cross-fade 300ms, cards 450ms stagger 70ms on open, reduced-motion off.
Tokens: features/telegram/src/tokens-v3.css (--qw-* + --v3-* aliases).
Screenshots (TEST dummy): scripts/screenshots-quiet-wealth.mjs.
