# Pocket Ledger Development Instructions

## Mandatory workflow

- One checkpoint is one validated scope.
- Do not continue automatically after HOLD or FAIL.
- Do not perform post-PASS cleanup inside the same checkpoint.
- Every code change must receive relevant tests after the final code change.
- Documentation must match actual evidence.
- Every checkpoint must end with a clean Git working tree.
- Corrective work requires a separate checkpoint.

## Prohibited operations without explicit approval

- GitHub push, pull, fetch, merge, rebase, or remote changes
- Application source changes outside the authorized checkpoint
- Database migrations or writes to DEV/Production
- Restarting existing DEV or Production services
- Production deployment or route cutover
- Financial logic changes
- Live Telegram bot execution outside authorized bot checkpoints
- Creating tunnels or public exposure outside authorized HTTPS checkpoints

## Secret and background-process safety

- Never commit or log Telegram bot tokens or credentials.
- Use ignored `.env*` local files for local secrets.
- Do not create unnamed or uncontrolled background jobs.
- Known TEST processes must be bound to loopback and remain independently stoppable.

## Database and financial authority

- DEV, Telegram TEST, and Production SQLite databases remain separate.
- Telegram UI/bot code never accesses SQLite directly.
- FastAPI/domain services remain authoritative for financial mutations.
- Telegram code does not reconstruct balances or movement topology.

## Commit and documentation rules

- Commit only approved local scope.
- Never push.
- Stage and inspect the full staged inventory.
- Exclude databases, secrets, virtual environments, node_modules, logs,
  generated frontend builds, and test caches.
- Preserve historical Markdown evidence and update it only with actual results.
