# ADR: Telegram Mini App and FastAPI Architecture

**Status:** Accepted documentation decision; implementation NOT STARTED  
**Date:** 10 Dec 2026

## Context

Pocket Ledger is a FastAPI modular monolith with authoritative SQLAlchemy domain
services, a Jinja/HTMX reference UI, and a React `/ui-shell` UI.

The Telegram Mini App must become the primary UI without duplicating financial
logic or weakening existing validation, audit, edit, delete, reconciliation,
or stale-state protections.

## Decision

Telegram is a presentation and distribution layer only.

- React remains a required UI implementation technology.
- FastAPI remains the single financial mutation authority.
- Existing domain services remain the implementation of financial rules.
- The Telegram client is not permitted direct SQLite access.
- Telegram TEST uses a dedicated SQLite database and the same application code.
- DEV and Production database paths remain separate.
- Existing web routes remain available until an explicit future cutover is authorized.
- Telegram init-data and bot identity must be verified server-side before any
  trusted Telegram mutation is enabled.
- Node-RED is excluded.

## Why

The repository already separates HTTP presentation from SQLAlchemy transaction
services. Reusing `/api/v1/*` avoids a second accounting implementation and
preserves existing audit and conflict behavior.

## Consequences

Telegram-specific code should remain isolated under `features/telegram/`.

Later implementation will need:

- A Telegram bot launcher.
- Server-side init-data verification.
- Telegram identity/session authorization.
- A dedicated TEST runtime and SQLite database.
- Mini App theme and mobile navigation integration.
- API error mapping for stale edit/delete conflicts and domain validation.

## Actual repository references

- FastAPI application: `app/main.py`
- Versioned API: `app/api/v1.py`
- Domain services: `app/services/transactions.py`
- SQLAlchemy environment: `app/db.py`
- React application: `frontend/src/App.tsx`
- React API client/types: `frontend/src/api/client.ts`,
  `frontend/src/types/api.ts`

No Telegram implementation evidence exists in this baseline.

