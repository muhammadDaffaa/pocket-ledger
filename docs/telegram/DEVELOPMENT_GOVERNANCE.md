# Pocket Ledger Permanent Development Governance

**Branch:** `feature/telegram-miniapp`
**Status:** Active repository governance
**Date:** 11 Dec 2026

## Purpose

This document prevents cross-checkpoint changes, unvalidated cleanup,
uncontrolled background work, and Git or database drift.

## Mandatory execution rules

1. One checkpoint has exactly one explicitly authorized scope.
2. Do not automatically continue after HOLD or FAIL.
3. Do not make post-PASS source changes inside a completed checkpoint.
4. No cross-checkpoint cleanup; place corrective work in a separate
   explicitly authorized checkpoint.
5. Every code change requires a relevant test or validation command.
6. Tests must run after the final code change, before commit or PASS.
7. Documentation must match actual evidence and must not claim unexecuted tests.
8. Commits are local unless a GitHub push is explicitly approved.
9. Never push, pull, fetch, merge, rebase, or change remotes without explicit approval.
10. No uncontrolled background jobs or unnamed processes.
11. DEV and Production databases are not modified for Telegram development.
12. Financial logic changes require explicit approval.
13. Never commit, log, or chat Telegram tokens or other secrets.
14. Never mark a checkpoint PASS without evidence.
15. Every checkpoint ends with a clean Git working tree.
16. Corrective work requires a separate checkpoint and validation.
17. Stop immediately if unexpected source, database, service, or Git activity appears.

## Scope separation

Infrastructure, bot, UI, authentication, read-only features, wizard,
write integration, transfer, and regression work must remain separate
checkpoints. A later checkpoint must not silently repair a prior checkpoint.

## Git requirements

- Preserve the current branch and baseline unless branch creation is explicitly authorized.
- Inspect staged files before every commit.
- Commit only approved scope.
- Exclude `.env`, SQLite databases, virtual environments, dependencies,
  build output, caches, logs, and runtime artifacts.
- Never amend a commit unless explicitly authorized.

## Runtime requirements

- DEV remains isolated on `8012`.
- Telegram TEST remains isolated on `127.0.0.1:8013`.
- Production remains unchanged on its existing container and loopback port.
- Background services require a known shell/process ID or service unit.
- Stop or alter only the authorized TEST process.

## Financial safety

- FastAPI/domain services remain authoritative.
- Telegram code must not access SQLite directly.
- Telegram code must not duplicate accounting calculations.
- TEST-only writes require explicit guard and confirmation.
- Idempotency and backend audit/balance behavior must be validated.

## Documentation requirements

After each checkpoint record:

- checkpoint ID
- date
- branch
- commit SHA
- scope
- changed files
- test commands
- expected result
- actual result
- evidence IDs
- verdict
- rollback procedure
- open items

## Stop conditions

HOLD or FAIL immediately for:

- unexpected working-tree changes
- database SHA or integrity drift
- service or listener drift
- secret exposure
- missing or stale test evidence
- cross-checkpoint implementation
- unapproved production or DEV mutation
