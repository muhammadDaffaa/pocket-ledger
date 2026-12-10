# Pocket Ledger Telegram Mini App Plan

**Status:** Documentation baseline; implementation NOT STARTED  
**Branch:** `feature/telegram-miniapp`  
**Baseline:** `ef1d72199f62734a63397b668e46d38846058f36`  
**Date:** 10 Dec 2026

## Objective

Document the transition from standalone web as the primary UI to a Telegram
Mini App while retaining FastAPI and SQLAlchemy as the authoritative financial
backend.

## Locked decisions

- Telegram Mini App becomes the primary UI only after authorized implementation gates pass.
- FastAPI remains the authoritative financial backend.
- Existing financial business logic remains unchanged.
- The existing web application remains a functional reference and rollback option.
- React is used for the Mini App.
- A Telegram bot provides the Mini App launcher.
- Node-RED is excluded.
- Telegram source belongs under `features/telegram/` when implementation begins.
- DEV and Telegram TEST use separate SQLite databases.
- Production remains untouched.
- Functionality takes priority over visual polish.
- Existing financial requirements are not silently removed or deferred.

## Current implementation status

Telegram Mini App implementation is NOT STARTED.

Existing evidence indicates:

- Expense, Income, Transfer, advanced batch operations, transaction edit/delete,
  balance correction, Activity Timeline, account settings, budgets, savings
  goals, and financial analytics are implemented in the FastAPI/domain services.
- The React web candidate exists under `frontend/src/`.
- The current FastAPI application exposes `/api/v1/*` routes and legacy
  Jinja/web routes.
- No Telegram source, bot launcher, init-data verification, or dedicated
  Telegram TEST database configuration exists.

## Runtime architecture

```text
Telegram client
  -> Telegram bot launcher
  -> React Mini App (future features/telegram/)
  -> FastAPI /api/v1/*
  -> existing domain services
  -> environment-selected SQLite database
```

Required environments:

- Existing DEV: `data/pocket_ledger.db`
- Dedicated Telegram TEST: separate SQLite database selected only by server configuration
- Production: unchanged and out of scope

The Mini App must not access SQLite directly or reconstruct financial movement
topology. Presentation code may validate basic inputs, but authoritative
financial decisions remain in FastAPI/domain services.

## Implementation sequence

Implementation may begin only through later explicitly authorized batches.
This document does not authorize B02 or any source implementation.

Expected sequence:

1. Telegram foundation and Telegram init-data verification.
2. Read-only HOME, ACTIVITY, ACCOUNTS, and Settings views.
3. Review and mutation flows for Expense, Income, Transfer, edit, delete,
   and balance correction.
4. Advanced split expense and split funding flows.
5. End-to-end regression and Telegram TEST isolation.

## Rollback

The existing Jinja web application and React `/ui-shell` application remain
rollback/reference surfaces. A Telegram failure must not alter or remove them.

