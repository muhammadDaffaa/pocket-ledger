# Portfolio concepts mapping — Pocket Ledger Journey (DEVTEST)

Date: 29 Dec 2026 · Status: DEVTEST only, Production untouched
pending owner UAT + explicit go.

## Provenance and boundary

Concepts were adopted from a static-analysis report of a
third-party Indonesian dividend-tracker app. Only the *ideas*
were adopted. No code, assets, UI layout, wording, branding, or
data sources were copied; every implementation here is original
Pocket Ledger code. No personal figures appear in this document;
examples use dummy tickers.

## Mapping

| Concept (idea) | Pocket Ledger home | Rule applied |
|---|---|---|
| Per-position profit/loss | Journey → Stocks bought, per holding | Verified snapshot only; price date labelled; missing price = MISSING, excluded from priced totals, never valued at cost |
| Total return incl. dividends | Per holding + per-currency group | Market value + recorded RECEIVED dividends − cost basis; if any priced holding lacks a dividend figure the group total is MISSING, not a partial sum |
| Dividend calendar | Journey → Dividend calendar | EXPECTED (announced) and RECEIVED in separate columns, never summed; undated expected records counted, not placed |
| Dividend projection | Calendar footer | ESTIMATE only from announced EXPECTED rows with a pay date in the next 12 months, basis stated; otherwise "no estimate" — received history is never extrapolated |
| Home-screen dividend widget | Journey → Next dividend card | Earliest EXPECTED schedule with cum/pay countdown; overdue flagged, never auto-marked received. (A Telegram Mini App cannot place Android home-screen widgets; the card is the in-app equivalent.) |
| Dividend notifications | Not built | Would need a scheduled job + owner approval; parked as a proposal, not silently added |
| Broker PDF transaction import | Journey → Stockbit PDF import (DEVTEST only) | Upload → draft preview → explicit Confirm; uploading writes nothing; confirm upserts holding snapshots only, ledger balances never move; exact-file dedupe; partial-history tickers blocked |
| Diversification / allocation | Existing allocation % per holding | Share of priced market value per currency; IDR and USD never mixed without FX |
| Targets | Existing dividend target | RECEIVED YTD vs target; expected shown separately |

## Deliberately not adopted

- Scraped market/dividend data feeds and third-party CORS
  proxies: Pocket Ledger stays 0-token deterministic and
  verified-data-only; prices enter as dated snapshots.
- Freemium licensing, manual QRIS payment, self-update:
  not applicable to a personal ledger.
- Health score: no verified inputs to score honestly today;
  would be invented precision. Parked.

## Stockbit PDF import — known limits (UNVERIFIED layout)

Built without a sample file. The parser is stdlib-only
(FlateDecode streams, Tj/TJ text operators) with a tolerant row
grammar: `date TICKER BUY|SELL|BELI|JUAL qty [lot|lembar|shares]
price`, Indonesian number grouping supported. Quantity without
a unit is treated as shares and flagged in the draft. PDFs with
custom font encodings may extract zero rows — that produces an
empty draft with a warning, never a guess. A real sample file
(owner-provided, dummy or redacted first) is required to verify
the layout before any Production consideration.

## Gates

- DEVTEST first; Production endpoints for import return 404
  until the owner approves after UAT.
- Received ≠ Expected ≠ Estimate everywhere.
- Confirm-only writes; dedupe on exact batch fingerprint.
- 0-token runtime: deterministic code, no LLM calls.
