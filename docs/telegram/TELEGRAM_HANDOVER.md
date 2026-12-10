# Telegram Mini App Open Items and Handover

**Status:** Handover baseline; implementation NOT STARTED  
**Branch:** `feature/telegram-miniapp`  
**Baseline:** `ef1d72199f62734a63397b668e46d38846058f36`  
**Date:** 10 Dec 2026

## Open items

1. Choose a later authorized batch to begin Telegram foundation work.
2. Design server-side Telegram init-data verification.
3. Design dedicated Telegram TEST process and SQLite environment.
4. Establish synthetic Telegram TEST fixtures.
5. Decide bot launcher deployment and Mini App URL architecture.
6. Revalidate existing G07 gates 03–11 if required.
7. Add automated Telegram frontend and API tests.
8. Establish authentication and authorization contracts before mutations.
9. Implement and validate the B02-B dedicated Telegram TEST runtime.
10. Provide approved Telegram bot token and HTTPS Mini App URL for B03-B continuation.
11. Implement TGB-02 Telegram numeric-ID authorization allowlist.

## Known dependencies

- Existing FastAPI `/api/v1/*` API.
- Existing SQLAlchemy domain services.
- Existing edit-token and stale-delete protections.
- Existing React API types and presentation patterns.
- Existing Jinja and React web fallback.

## Not authorized

- Application code changes
- Database initialization or migration
- Dependency installation
- Service restart
- GitHub push
- Production deployment
- Telegram implementation
- Commit creation

## Handover verdict

Documentation baseline complete; implementation NOT STARTED.

