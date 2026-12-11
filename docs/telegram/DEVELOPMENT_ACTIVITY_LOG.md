# Telegram Mini App Development Activity Log

**Branch:** `feature/telegram-miniapp`  
**Baseline commit:** `ef1d72199f62734a63397b668e46d38846058f36`  
**Date:** 10 Dec 2026

## B01-C Documentation Baseline

### Objective

Establish the Telegram Mini App documentation baseline without application
implementation or database/runtime changes.

### Changes

- Created `docs/telegram/` documentation.
- Preserved existing Markdown and repository source.
- No application code changed.
- No dependency, database, service, deployment or Git push action was performed.
- No commit was created for this documentation batch.

### Verification

- Baseline branch was `main`.
- HEAD was `ef1d72199f62734a63397b668e46d38846058f36`.
- Working tree was clean before branch creation.
- Branch `feature/telegram-miniapp` was created at the unchanged baseline.
- Existing Jinja and React source remain unmodified.
- G07-03 onward remains UNVERIFIED.

### Known issues

- Telegram implementation is NOT STARTED.
- Telegram authentication is MISSING.
- Telegram TEST database configuration is PARTIAL/UNVERIFIED.
- Telegram bot launcher is MISSING.
- No Telegram automated test suite exists.

### Rollback

To return to the baseline branch:

```bash
git switch main
```

No database or application rollback is required. If documentation changes
are not wanted, remove or revert only files under `docs/telegram/` after
an authorized Git operation.

## B02-A - Isolation Assessment

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Implementation status:** NOT STARTED

### Evidence

- Branch: `feature/telegram-miniapp`
- Baseline/HEAD at start: `3bf649ca1184804e562ed8cc0b49cf09f24e9b82`
- DEV database: `data/pocket_ledger.db`
- DEV SHA:
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`
- DEV Alembic head: `c84a1f2d3b4e`
- DEV integrity: `ok`
- DEV foreign-key check: empty
- Production database SHA:
  `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`
- Production integrity: `ok`
- Production foreign-key check: empty
- Production Alembic head: `c84a1f2d3b4e`
- DEV health: `200`
- Production health: `200`
- Dedicated TEST port candidate: `8013` available
- DEV listener: `127.0.0.1:8012`
- Production listener: `127.0.0.1:8002`

### Isolation design

The existing application already supports environment-specific SQLite selection
through `DATABASE_URL`. Alembic also honors `DATABASE_URL` in `migrations/env.py`.

For B02-B, the proposed TEST runtime is:

- Separate database:
  `data/pocket-ledger-telegram-test.db`
- Separate local port: `8013`
- Environment:
  `DATABASE_URL=sqlite:////home/raspi/pocket-ledger/data/pocket-ledger-telegram-test.db`
- Existing migration mechanism:
  `DATABASE_URL=<TEST URL> .venv/bin/alembic -c alembic.ini upgrade head`

No DEV or Production configuration or database was changed during B02-A.

## B02-B - Test Environment

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Implementation status:** NOT STARTED

### Evidence

- TEST database:
  `/home/raspi/pocket-ledger/data/pocket-ledger-telegram-test.db`
- TEST SHA:
  `dc7ee586b20c9256c55caf0f338dbf739a30efda4e3bf1bd3f98892c9812cb79`
- TEST revision: `c84a1f2d3b4e`
- TEST integrity: `ok`
- TEST foreign-key check: empty
- TEST accounts/categories/transactions: `0`
- TEST listener: `127.0.0.1:8013`
- TEST process PID: `3288048`
- TEST `/health`: `200`
- TEST `/api/v1/health`: `200`
- TEST `/openapi.json`: `200`
- TEST accounts/categories/history: empty collection/paginated empty result
- DEV SHA unchanged:
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`
- Production SHA unchanged:
  `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`
- No real data was copied.
- No direct database access is performed by Telegram UI code.

### TEST runtime configuration

Approved secret-free configuration:
`features/telegram/telegram-test.env`

## B02-C - Isolation Validation

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Implementation status:** NOT STARTED

### Evidence

- Existing backend pytest: `257 passed`, `0 failed`
- TEST `/health`: `200`
- DEV `/health`: `200`
- Production `/health`: `200`
- DEV integrity: `ok`
- DEV foreign-key check: empty
- TEST integrity: `ok`
- TEST foreign-key check: empty
- TEST database SHA:
  `dc7ee586b20c9256c55caf0f338dbf739a30efda4e3bf1bd3f98892c9812cb79`
- DEV database SHA unchanged:
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`
- Production database SHA unchanged:
  `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`

## TGB-01 - Bot Foundation

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** Pure Telegram bot long-polling foundation only

### Changed files

- `features/telegram/bot.py`
- `features/telegram/test_bot.py`
- `requirements.lock.txt`
- Telegram development activity documentation

### Validation

- Python: `3.13.5`
- Library: `python-telegram-bot==22.8`
- Credential file: `.env.telegram.local`, mode `600`
- Credential value: present and never printed
- Long-polling startup: PASS
- Telegram `getMe`: PASS
- HTTPX/Telegram network logs: masked against URL/token leakage
- `/start` handler test: PASS
- `/help` handler test: PASS
- Graceful shutdown: implemented
- Bot tests: `5 passed`
- Backend full pytest: `262 passed`
- Telegram Mini App typecheck: PASS
- Telegram Mini App tests: `3 passed`
- Telegram Mini App build: PASS

### Isolation

- DEV SHA unchanged:
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`
- Production SHA unchanged:
  `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`
- TEST SHA unchanged:
  `dc7ee586b20c9256c55caf0f338dbf739a30efda4e3bf1bd3f98892c9812cb79`
- No financial operations are enabled.

## TGB-02 - Authorization

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** Telegram numeric-ID allowlist and private-chat restriction

### Changed files

- `features/telegram/authorization.py`
- `features/telegram/bot.py`
- `features/telegram/test_bot.py`
- Telegram development activity documentation

### Validation

- Authorized numeric user synthetic test: PASS
- Unauthorized numeric user synthetic test: PASS
- Supergroup/group synthetic test: PASS
- Missing allowlist behavior: deny-all
- Username identity: not trusted
- Public group access: restricted
- Authorization tests: `8 passed` within Telegram bot suite
- Backend full pytest: `265 passed`
- Telegram Mini App typecheck/tests/build: PASS

### Server configuration

No real numeric allowlist was added because no approved user ID was provided.
The server reads `TELEGRAM_ALLOWED_USER_IDS` from `.env.telegram.local`.
Until configured, the bot denies all updates.

### Isolation

- DEV SHA unchanged
- Production SHA unchanged
- TEST SHA unchanged

## LIVE-01A - Runtime Inspection

**Date:** 11 Dec 2026
**Verdict:** PASS
**Scope:** Read-only runtime ownership and listener inspection

- DEV FastAPI: `127.0.0.1:8012`, PID `869103`
- TEST FastAPI: `127.0.0.1:8013`, PID `3322401`
- Production: Docker container, loopback `127.0.0.1:8002`
- No duplicate Telegram bot process found
- DEV/TEST/Production health: `200`
- TEST API terminal shell remained the existing known shell `846`

## LIVE-01B - Telegram User Enrollment

**Date:** 11 Dec 2026
**Verdict:** HOLD
**Scope:** Numeric-ID discovery and server-side allowlist readiness

### Changes

- Added private-chat `/whoami` identity-discovery command.
- Added authorization tests for private/group/authorized/unauthorized behavior.
- No Telegram bot process was started.
- No credential or user ID was printed or logged.
- No unknown user was auto-authorized.

### Evidence

- Authorization and Telegram suite: `27 passed`
- Allowlist configuration: missing
- Numeric allowlist ID count: `0`
- DEV SHA unchanged
- Production SHA unchanged

### Hold reason

A real numeric Telegram user ID was not supplied or discovered. The server
allowlist remains deny-all. LIVE-02 is not authorized until the numeric ID
is approved and configured.

## LIVE-01B - Allowlist Resolution

**Date:** 11 Dec 2026
**Verdict:** HOLD
**Scope:** Server-side Telegram numeric-ID allowlist

### Exact configuration mechanism

- Implementation: `features/telegram/authorization.py`
- Loader: `load_allowed_user_ids()`
- Environment variable: `TELEGRAM_ALLOWED_USER_IDS`
- Private environment file: `.env.telegram.local`
- Format: comma-separated digits, for example `123456,789012`
- Authorization rule: private chat plus numeric ID membership
- Missing or invalid values: deny-all

### Resolution state

No numeric Telegram user ID was supplied during this checkpoint.
The environment file remains mode `600`, the allowlist remains unconfigured,
and no user was auto-authorized.

LIVE-02 remains blocked.

## LIVE-01B Resume

**Date:** 11 Dec 2026
**Verdict:** HOLD
**Scope:** Resume allowlist validation

### Blocker

The implementation expects `TELEGRAM_ALLOWED_USER_IDS` in
`.env.telegram.local` or process environment.

Observed:

- `.env.telegram.local` exists and mode is `600`.
- Private env keys do not contain `TELEGRAM_ALLOWED_USER_IDS`.
- Process environment value is missing.
- Numeric allowlist ID count: `0`.
- Authorization tests: `27 passed`.
- DEV/TEST/Production health: `200`.
- No LIVE-02 bot process was started.

No numeric ID was exposed or printed. The allowlist remains deny-all.

## LIVE-01B Final Resolution

**Date:** 11 Dec 2026
**Verdict:** PASS
**Scope:** Private Telegram numeric-ID allowlist validation

### Evidence

- Environment file exists and mode is `600`.
- `TELEGRAM_ALLOWED_USER_IDS` loads through `load_allowed_user_ids()`.
- Numeric allowlist entries: loaded and numeric.
- Authorized private user behavior: PASS
- Unauthorized private numeric user behavior: PASS
- Group access behavior: PASS
- Telegram authorization suite: `27 passed`
- Telegram bot process: not started
- DEV/TEST/Production health: `200`
- DEV/Production DB hashes unchanged
- No numeric IDs or credentials are recorded in this log
- No LIVE-02 startup performed

## LIVE-01B Backend Revalidation and Multi-User Assessment

**Date:** 11 Dec 2026
**Verdict:** PASS
**Scope:** Standalone Pocket Ledger backend; Telegram authorization,
TEST API integration boundaries, regression, and read-only multi-user
assessment. LIVE-02 was not started and the Telegram bot was not started.

### Baseline and authorization evidence

- Branch: `feature/telegram-miniapp`; working tree was clean at baseline.
- Baseline HEAD already contained the LIVE-01B allowlist enrollment fix;
  the earlier HOLD entries above are historical.
- Production Docker/Caddy boundary, DEV `8012`, and Telegram TEST
  `127.0.0.1:8013` health checks returned `200`.
- `.env.telegram.local` exists with mode `600`.
  `TELEGRAM_ALLOWED_USER_IDS` is configured with numeric entries only;
  no user ID or credential is recorded here.
- `load_allowed_user_ids()` reads comma-separated numeric IDs from
  `.env.telegram.local`; missing, empty, or invalid-only configuration
  resolves to deny-all, and invalid entries are filtered out.
- Authorization uses numeric Telegram user ID plus private-chat type;
  username is not an authorization factor.
- Authorized private update: PASS. Unauthorized private update: rejected.
  Authorized group/supergroup update: rejected. Unauthorized callback:
  rejected with a generic access-denied response and no financial data.
- `/whoami` remains an enrollment-only private-chat command that reveals
  only the requester's own numeric ID and does not auto-authorize it.

### Backend integration findings and changed files

- `features/telegram/read_api.py`
- `features/telegram/test_read_api.py`
- `docs/telegram/DEVELOPMENT_ACTIVITY_LOG.md`

- Telegram TEST reads now enforce the same dedicated
  `http://127.0.0.1:8013` boundary already enforced for TEST writes;
  a non-TEST `POCKET_LEDGER_TEST_API_URL` is rejected before any request.
- Account listing now merges `balance_as_of` from the TEST
  financial-position contract into `current_balance`, instead of letting
  the Telegram Accounts view fall back to stale `opening_balance` because
  `AccountResponse` does not expose the service-computed current balance.
- TEST GET contracts validated with status/shape only: accounts,
  categories, transaction history, transaction detail, transaction
  activity, financial position, cash flow, and audit events returned `200`.
- Expense, income, and transfer POST contracts were inspected through
  OpenAPI only; no financial write was performed in this checkpoint.
- No financial endpoint, financial business logic, React application,
  DEV database, Production database, or running service was modified
  or restarted.

### Multi-user assessment

Scenario A, multiple Telegram users sharing one ledger: **PARTIAL**.
The numeric allowlist, private-chat restriction, per-user wizard sessions,
and user-scoped confirmation keys already support multiple authorized
Telegram users against one shared TEST ledger. Missing pieces are
role-based permissions, durable idempotency, and reliable actor
attribution; audit events have `actor`/`source` fields, but current
financial services commonly record actor as `UNKNOWN`, and FastAPI has
no authenticated user dependency.

Scenario B, isolated personal ledgers per Telegram user: **MISSING**.
There is no user, household, tenant, or ledger ownership model;
accounts, categories, budgets, savings goals, transactions, movements,
and audit events have no owner/ledger foreign key, account names are
globally unique, budget configuration is effectively singleton, and
queries have no tenant isolation predicate. Supporting isolated ledgers
requires an explicit ownership model and migration, composite uniqueness,
authorization dependencies, query-level isolation in every service,
tenant-scoped audit/idempotency, and negative cross-tenant tests.
No multi-tenancy was implemented in this checkpoint.

Recommended architecture: keep Pocket Ledger standalone. For a shared
household, add authenticated principals and roles first, then propagate
actor attribution into audit events. For isolated personal ledgers,
introduce a `ledger` aggregate and membership/role model before adding
ownership columns and backfilling the existing single ledger; do not
infer ownership from Telegram IDs alone. Main migration risks are
global unique constraints, singleton budget configuration, unscoped
queries, backup/restore boundaries, and accidental cross-ledger access.

### Regression evidence

- Telegram suite: `29 passed`.
- Backend suite: `257 passed`.
- DEV, Telegram TEST, and Production database SHA-256 values were
  unchanged before and after validation.
- DEV, Telegram TEST, and Production health remained `200`.
- Telegram bot process was not started; LIVE-02 remains NOT STARTED.

### Open items

- Add authenticated FastAPI principals/roles before any non-TEST
  multi-user access; network reachability is not user authorization.
- Propagate actor attribution instead of `UNKNOWN` for shared-ledger use.
- Decide shared-household versus isolated-ledger product direction
  before any schema migration.
- `features/telegram/telegram-test.env` remains tracked by Git; remove it
  from tracking and ignore `*.env` in a separate authorized checkpoint.
- Next checkpoint requires separate authorization; do not start LIVE-02
  automatically.

## SEC-02 Design + SEC-05 Config Hardening

**Date:** 11 Dec 2026
**Verdict:** PASS
**Scope:** Read-only network-containment design plus environment
configuration cleanup. DEV network configuration, systemd, Caddy,
firewall, application behavior, databases, and Production were not
modified. Authentication was not implemented and the Telegram bot was
not started.

### Baseline and findings

- Branch `feature/telegram-miniapp` at
  `12404fed0e86b0a20117274a13e70c0f300b0b03`; working tree was clean
  before this checkpoint and no Git remote is configured.
- Production `127.0.0.1:8002`, DEV `0.0.0.0:8012`, and Telegram TEST
  `127.0.0.1:8013` health checks returned `200`.
- DEV, Telegram TEST, and Production SQLite files are separate files
  with distinct inodes and SHA-256 values.
- DEV LAN preview is a documented dependency, so binding DEV to
  loopback would remove direct LAN browser access. It would not affect
  Production Caddy, Telegram TEST, or local health checks.
- Caddy reverse-proxies only to Production `127.0.0.1:8002`; no Caddy
  route to DEV `8012` or TEST `8013` was found. No Caddy basic/forward
  authentication directive was found.
- Firewalld is active, but its rules were not readable in this
  checkpoint; firewall protection for DEV remains UNVERIFIED.
- Tailscale is running on the Raspberry Pi with one peer. Tailscale
  reachability is not application authentication.
- `features/telegram/telegram-test.env` contained only TEST host,
  TEST port, and a credential-free SQLite `DATABASE_URL` for the
  isolated TEST database. No bot token, allowlist, password, or other
  credential key was present. Values are not recorded here.

### Recommended containment design

1. In a separate authorized operations checkpoint, change DEV Uvicorn
   from `0.0.0.0:8012` to `127.0.0.1:8012`.
2. Access DEV remotely through an SSH local forward or a Tailscale
   Serve/private proxy restricted by tailnet ACL to the administrator
   device. Do not merely bind DEV to the Tailscale interface while
   FastAPI authentication is absent.
3. Keep Caddy limited to Production `127.0.0.1:8002`; do not add a DEV
   or TEST Caddy route as a substitute for authentication.
4. After loopback binding is verified, remove any firewalld LAN rule
   for TCP `8012` in the same authorized operations checkpoint.
5. If LAN DEV preview is temporarily essential, restrict TCP `8012`
   by firewall source address to the administrator device and treat it
   as a time-boxed exception, not the target design.

Rollback for the future network change: restore the DEV unit host to
`0.0.0.0`, restore the prior firewall rule only if it existed, restart
only `pocket-ledger-dev.service`, then verify the listener, DEV health,
Production health, TEST health, and unchanged database hashes. That
rollback was not executed in this checkpoint.

### Changed files

- `.gitignore`
- `features/telegram/telegram-test.env.example`
- `features/telegram/telegram-test.env` removed from the Git index only
- `docs/telegram/DEVELOPMENT_ACTIVITY_LOG.md`

The local runtime `telegram-test.env` was preserved byte-for-byte and
its mode was tightened from `664` to `600`. Git now ignores `*.env`
while allowing `*.env.example`. The example contains only sanitized
loopback TEST configuration and a TEST SQLite path.

### Validation evidence

- Runtime env SHA-256 unchanged before and after cleanup.
- Runtime env remains present locally, is ignored, and is no longer
  tracked; the example file is not ignored.
- Telegram suite: `29 passed`.
- Backend suite: `257 passed` with 3 existing warnings.
- DEV, Telegram TEST, and Production database SHA-256 values were
  unchanged before and after cleanup and tests.
- Production, DEV, and Telegram TEST health remained `200`.
- No secret, database, service, systemd, Caddy, firewall, or
  Production change was staged.

### Rollback

Before commit, rollback is to restore `.gitignore`, remove the example
file, and re-add the preserved runtime env file to the Git index.
After commit, use a normal revert commit; do not rewrite history.
Re-tracking the runtime env file is not recommended.

## S1 - Security Foundation Design

**Date:** 11 Dec 2026
**Verdict:** PASS
**Scope:** Design only. Muse was the sole active executor and GitHub
Copilot remained on HOLD. No networking, Caddy, Production, financial
logic, React, database schema, Telegram runtime, or authentication
implementation was changed. S2 and S3 were not started.

### Baseline and evidence

- Branch `feature/telegram-miniapp` at
  `3e511bb26ba0536a49211dbb7a3df504b0c56ab2`; working tree was clean
  before S1 and no Git remote is configured.
- Production `127.0.0.1:8002`, DEV `0.0.0.0:8012`, and Telegram TEST
  `127.0.0.1:8013` health checks returned `200`.
- OpenAPI evidence: Production 81 operations with 0 secured; DEV and
  TEST 83 operations each with 0 secured; no security schemes.
- Legacy `/api/*`, v1 `/api/v1/*`, server web/HTMX, React, Telegram
  bot, Telegram Mini App, and test consumers were mapped.
- React uses same-origin `/api/v1/*` fetch calls without credentials or
  CSRF handling. Telegram Python uses loopback TEST `/api/v1/*` calls.
  Mini App currently calls health only and does not validate Telegram
  `initData`.

### Design decision

The evidence-backed design is recorded in
`docs/security/S1_SECURITY_FOUNDATION_DESIGN.md`. It recommends:

- DEV loopback binding with SSH forwarding or ACL-restricted Tailscale
  access in a separate operations checkpoint.
- FastAPI-native authenticated principal and viewer/operator/admin
  role enforcement across legacy, v1, web, and React consumers.
- Browser session cookie plus CSRF protection; scoped bearer
  credentials for non-browser API clients.
- Telegram bot service credential plus short-lived signed actor
  assertion after numeric-ID/private-chat allowlist validation.
- Server-side Telegram Mini App `initData` validation before any
  financial access.
- Environment-scoped credentials and server-side TEST database
  identity assertion so TEST access cannot authorize Production.
- Configuration-based identity first, avoiding schema change and
  multi-tenancy in the security foundation.

### Changed files

- `docs/security/S1_SECURITY_FOUNDATION_DESIGN.md`
- `docs/telegram/DEVELOPMENT_ACTIVITY_LOG.md`

### Validation evidence

- Telegram suite: `29 passed`.
- Backend suite: `257 passed` with 3 existing warnings.
- DEV, Telegram TEST, and Production database SHA-256 values were
  unchanged.
- Production, DEV, and Telegram TEST health remained `200`.
- No secret or numeric Telegram ID was recorded.

### Rollback and next gate

Rollback is a normal revert of the S1 documentation commit. S2
financial accountability requires S1 PASS plus explicit implementation
approval. S3 Telegram LIVE requires S2 PASS plus explicit
authorization. Neither was executed automatically.

## TGB-08 - Final Regression

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** Backend, React, Telegram, API, authorization, callback, isolation, and rollback

### Validation

- Backend full pytest: `283 passed`
- Focused Telegram bot suite: `26 passed`
- Existing React typecheck: PASS
- Existing React tests: `28 passed`
- Existing React build: PASS
- Existing React lint: warnings only, no new material error
- Telegram Mini App typecheck: PASS
- Telegram Mini App tests: `3 passed`
- Telegram Mini App build: PASS
- TEST stop/restart: PASS
- DEV health: `200`
- TEST health: `200`
- Production health: `200`
- DEV integrity: `ok`
- TEST integrity: `ok`
- DEV/TEST foreign-key checks: empty
- Callback replay protection: PASS
- Invalid/same-account rollback: PASS
- Expense and transfer balance movements: VERIFIED
- DEV/Production database hashes unchanged
- No public HTTPS/tunnel was created
- No Production change or deployment

### Remaining open items

- Configure approved real Telegram numeric allowlist when explicitly supplied.
- Continue to TGB09 or later work only through a separate authorization.
- TGB-08 stops the batch; no additional checkpoints were authorized beyond TGB-08.

## TGB-07 - Transfer

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** TEST-only transfer source/destination wizard and idempotency

### Changed files

- `features/telegram/write_api.py`
- `features/telegram/wizard.py`
- `features/telegram/menu.py`
- `features/telegram/test_write_api.py`
- `features/telegram/test_wizard.py`
- Telegram development activity documentation

### Validation

- Valid synthetic transfer: Transaction ID `2`
- Double-confirmation replay: one transfer POST/result
- Invalid same-account transfer: `422`
- History total: `2`
- AuditEvent count: `2`
- Cash opening: `1000000`
- Cash movement sum: `-22500`
- Cash actual: `977500`
- Bank opening: `500000`
- Bank movement sum: `10000`
- Bank actual: `510000`
- TEST integrity: `ok`
- TEST foreign-key check: empty
- DEV/Production database hashes unchanged
- No transfer code accesses SQLite directly

## TGB-06 - Controlled TEST Expense Writes

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** Controlled TEST-only expense confirmation and idempotency

### Changed files

- `features/telegram/write_api.py`
- `features/telegram/test_write_api.py`
- `features/telegram/wizard.py`
- `features/telegram/menu.py`
- Telegram development activity documentation

### Validation

- TEST-only base URL guard: PASS
- TEST writes disabled by default: PASS
- Explicit confirmation: implemented
- Double confirmation key replay: exactly one POST
- Live synthetic expense ID: `1`
- Opening balance: `1000000`
- Movement delta: `-12500`
- Actual balance: `987500`
- History total: `1`
- AuditEvent count: `1`
- Invalid underfunded expense: `422`
- Invalid expense mutation delta: `0`
- TEST integrity: `ok`
- TEST foreign-key check: empty
- Full pytest: `281 passed`
- Telegram Mini App typecheck/tests/build: PASS

### Isolation

- DEV SHA unchanged
- Production SHA unchanged
- TEST SHA is synthetic and separate

## TGB-05 - Transaction Wizard Preview

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** Expense/Income preview wizard only

### Changed files

- `features/telegram/wizard.py`
- `features/telegram/menu.py`
- `features/telegram/read_api.py`
- `features/telegram/test_wizard.py`
- Telegram development activity documentation

### Validation

- Expense/Income type selection: PASS
- Positive whole-Rupiah amount validation: PASS
- TEST account/category selection contracts: PASS
- Description/back/cancel navigation: PASS
- Review screen: PASS
- Confirm button: disabled in preview
- Multiple expense items: state/model supported
- Split funding: item/payment balance validation
- Underfunded/overfunded rejection: PASS
- Duplicate confirm prevention: PASS
- Session expiration: PASS
- No database write API call exists
- Focused Telegram tests: `21 passed`
- Backend full pytest: `278 passed`
- Telegram Mini App typecheck/tests/build: PASS

### Isolation

- DEV SHA unchanged
- Production SHA unchanged
- TEST SHA unchanged

## TGB-04 - Read-Only Financial Features

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** FastAPI TEST read-only account, balance, history, detail, and monthly summary

### Changed files

- `features/telegram/read_api.py`
- `features/telegram/menu.py`
- `features/telegram/test_read_api.py`
- Telegram development activity documentation

### Validation

- TEST `/api/v1/accounts`: empty collection, safe rendering
- TEST `/api/v1/transactions/history`: empty paginated result
- TEST financial position: actual API contract supported
- TEST monthly summary: actual analytics contracts supported
- Transaction detail: existing `/api/v1/transactions/{id}` contract
- Telegram-side balance calculation: NONE
- Financial mutation: NONE
- Focused Telegram tests: `14 passed`
- Backend full pytest: `271 passed`
- Telegram Mini App typecheck/tests/build: PASS

### Isolation

- DEV SHA unchanged
- Production SHA unchanged
- TEST SHA unchanged
- No financial operations were enabled

## TGB-03 - Interactive Menu

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Scope:** Reply/Inline keyboards and callback navigation without writes

### Changed files

- `features/telegram/menu.py`
- `features/telegram/bot.py`
- `features/telegram/test_menu.py`
- `features/telegram/test_bot.py`
- Telegram development activity documentation

### Validation

- Persistent reply keyboard: PASS
- Inline main/context keyboards: PASS
- Back/Cancel/Main Menu routes: PASS
- Invalid callback handling: PASS
- Callback TTL expiration handling: PASS
- Unauthorized callback rejection: PASS
- Financial writes: disabled
- Focused bot/menu tests: `13 passed`
- Backend full pytest: `270 passed`
- Telegram Mini App typecheck/tests/build: PASS

### Isolation

- DEV SHA unchanged
- Production SHA unchanged
- TEST SHA unchanged

## B03-B - Telegram Bot Launcher

**Date:** 10 Dec 2026  
**Verdict:** HOLD  
**Implementation status:** External bot integration NOT STARTED

### Evidence

- `TELEGRAM_BOT_TOKEN`: missing
- `TELEGRAM_MINIAPP_URL`: missing
- Telegram bot process: not started
- Telegram HTTPS endpoint: not configured
- No credential or URL value was fabricated
- No bot dependency was installed
- No Telegram API request was sent
- No financial mutation was implemented

### Required before continuation

Provide an approved bot token and HTTPS Mini App URL through a secret-safe
runtime configuration mechanism, or explicitly authorize an alternative
launcher integration. Continuation requires B03-B revalidation.
- TEST listener stopped and restarted independently on `127.0.0.1:8013`
- TEST restart PID: `3289053`
- DEV listener remained `127.0.0.1:8012`
- Production container image/restart/health unchanged

## B03-A - Mini App Foundation

**Date:** 10 Dec 2026  
**Verdict:** PASS  
**Implementation status:** Telegram React/Vite foundation created; bot and authentication NOT STARTED

### Changed files

- `features/telegram/package.json`
- `features/telegram/package-lock.json`
- `features/telegram/index.html`
- `features/telegram/vite.config.ts`
- `features/telegram/vitest.config.ts`
- `features/telegram/tsconfig*.json`
- `features/telegram/src/`
- `.gitignore`
- This activity log

### Validation

- Telegram package typecheck: PASS
- Telegram component tests: `3 passed`
- Telegram Vite build: PASS
- Add action: disabled
- No financial mutation API call exists in foundation
- Existing React application under `frontend/src/` unchanged
- TEST database SHA unchanged:
  `dc7ee586b20c9256c55caf0f338dbf739a30efda4e3bf1bd3f98892c9812cb79`
- DEV database SHA unchanged:
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`
- Production database SHA unchanged:
  `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`

## S1.1-B - Dedicated SSH Forwarding Access Decision

**Date:** 11 Dec 2026
**Verdict:** HOLD - containment not implemented by user decision
**Baseline:** `feature/telegram-miniapp` at `8850ce5d3a9b2356ae304c9bfacfcd627fa25985`

### Decision

- Alex explicitly chose to keep FastAPI DEV reachable on the LAN for now.
- DEV remains bound to `0.0.0.0:8012`.
- DEV loopback containment was not implemented.
- The residual risk is accepted by the user: DEV has no FastAPI authentication,
  so other LAN devices may be able to reach the DEV API/UI subject to network
  and firewall controls. Firewall protection for TCP 8012 remains UNVERIFIED.

### SSH key evidence

- A dedicated workstation public key was temporarily added as a separate
  authorized-key entry with
  `restrict,port-forwarding,permitopen="127.0.0.1:8012"`.
- Muse's existing restricted key was preserved unchanged.
- Workstation forwarding/browser validation did not complete.
- Alex approved removal of the unused workstation forwarding entry.
- The entry was removed and the resulting `authorized_keys` content matched
  the pre-S1.1-B backup exactly.
- Final authorized-key count: 1, with `restrict` options.
- `authorized_keys` mode: `600`.
- Muse SSH command access remained working after removal.
- No private key or credential was recorded.

### Runtime evidence

- DEV listener remained `0.0.0.0:8012`; health HTTP 200.
- Production listener remained `127.0.0.1:8002`; health HTTP 200.
- Telegram TEST listener remained `127.0.0.1:8013`; health HTTP 200.
- DEV database SHA unchanged:
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`
- TEST database SHA unchanged:
  `04c4ecd46e023f90e2c55bb048a8df0c82da510fd13af69029b3d2e493c8191b`
- Production database SHA unchanged:
  `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`
- No systemd, Caddy, firewall, service, database, or Production change was made.

### Rollback / future containment

- To revisit containment, create or re-authorize a dedicated workstation key,
  validate SSH forwarding and browser access, verify denial to Production and
  TEST, then bind DEV to loopback in a separate authorized checkpoint.
- To roll back a future loopback change, restore DEV host `0.0.0.0`, restart only
  `pocket-ledger-dev.service`, and verify listener, health, and database hashes.

## S2-A - Authentication Foundation (TEST-only)

**Date:** 11 Dec 2026
**Verdict:** PASS
**Baseline:** `feature/telegram-miniapp` at
`7b5772b5c71bd70984a1e47b21cde80ac6f788d5`, clean working tree, no remotes
**Executor:** Muse sole authorized writer; GitHub Copilot on HOLD

### Architecture decisions

- Additive FastAPI-native foundation; authentication is NOT enforced
  globally and existing legacy `/api/*`, v1 `/api/v1/*`, web/HTMX, and
  React routes keep their current behavior.
- Immutable `Principal` (subject, display name, roles, auth method,
  channel, environment, correlation ID, optional session ID) with
  roles `viewer` / `operator` / `admin` and a default-deny
  role-to-permission map per the S1 design. S1 "configurable" operator
  capabilities (edit/delete, budgets) default to denied.
- Environment-scoped bearer service credentials. Server configuration
  stores only SHA-256 token hashes
  (`POCKET_LEDGER_SERVICE_CREDENTIALS_JSON`, single-quoted compact JSON
  in the ignored mode-`600` runtime file); no secret is hardcoded,
  logged, or returned. Explicit error codes: `missing_credentials`,
  `invalid_credentials`, `credential_expired`, `environment_mismatch`,
  `insufficient_role`, `auth_not_configured`,
  `client_actor_not_trusted`. Client-supplied `X-Actor` is rejected;
  Telegram username is never an identity (numeric-ID private-chat
  allowlist unchanged).
- Safe structured security logging: outcome, reason, environment,
  subject, permission, correlation ID only.
- TEST-only integration: `GET /api/v1/auth/principal`
  (financial:read) and `GET /api/v1/auth/admin-check` (audit:read)
  are active only when the server process is
  `POCKET_LEDGER_ENV=test` + `POCKET_LEDGER_AUTH_MODE=enforce` AND the
  server-side database identity is the dedicated Telegram TEST
  database (`data/pocket-ledger-telegram-test.db`); otherwise 404
  (DEV/Production) or 503 fail-closed (identity mismatch). The probes
  expose no financial data and perform no mutation.
- Telegram TEST client (`read_api.py`, `write_api.py`) sends the
  service credential from `POCKET_LEDGER_TEST_SERVICE_TOKEN` when
  configured. Financial writes were NOT activated:
  `POCKET_LEDGER_TEST_WRITES_ENABLED` remains unset and the existing
  TEST-only write guard is unchanged. Bot was not started.
- One viewer credential `svc:telegram-test` (environment `test`,
  channel `telegram_bot`, expires 11 Mar 2027) was provisioned into
  the ignored mode-`600` `features/telegram/telegram-test.env`; the
  TEST API process on `127.0.0.1:8013` was restarted to load it.
  DEV (`0.0.0.0:8012`, LAN exception unchanged) and Production
  (`127.0.0.1:8002`, Docker/Caddy) were not restarted or modified.
  No schema, React, financial-service, or multi-tenancy change.

### Changed files

- `app/security/__init__.py`, `app/security/auth.py` (new)
- `app/api/security.py` (new), `app/main.py` (router registration only)
- `features/telegram/service_auth.py` (new),
  `features/telegram/read_api.py`, `features/telegram/write_api.py`
  (auth header only)
- `features/telegram/telegram-test.env.example` (names/placeholders)
- `tests/test_auth_foundation.py` (new),
  `features/telegram/test_service_auth.py` (new)
- `docs/security/S1_SECURITY_FOUNDATION_DESIGN.md` (status note),
  this log

### Evidence

- EV-S2A-01 Baseline: branch/HEAD matched the reported baseline,
  clean tree, no Git remotes; listeners Production `127.0.0.1:8002`,
  DEV `0.0.0.0:8012`, TEST `127.0.0.1:8013`; health 200 on all three.
- EV-S2A-02 Unit/integration tests:
  `pytest tests/test_auth_foundation.py features/telegram/test_service_auth.py -q`
  -> 19 passed (positive, missing/invalid, expiry, environment
  mismatch, role/default-deny, log redaction, DB identity, probe
  401/403/404/503/200, `X-Actor` rejection, Telegram allowlist).
- EV-S2A-03 Live TEST boundary after TEST-only restart: health 200;
  principal probe missing credential 401, invalid credential 401,
  valid viewer credential 200 (`svc:telegram-test`, viewer, test);
  viewer on admin-check 403; existing `GET /api/v1/accounts` still
  200 unauthenticated (unchanged by design); DEV probe 404.
- EV-S2A-04 Regression: `pytest tests/ -q` -> 274 passed;
  Telegram suite (bot/menu/read/wizard/write/service_auth) ->
  31 passed. No financial write was executed.
- EV-S2A-05 Database hashes unchanged before/after:
  DEV `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`,
  TEST `04c4ecd46e023f90e2c55bb048a8df0c82da510fd13af69029b3d2e493c8191b`,
  Production `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`.
- EV-S2A-06 Secret scan of the diff and code found no credential
  values; runtime credential file is Git-ignored with mode `600`.

### Remaining security gaps

- Existing financial endpoints (legacy, v1, web/HTMX, React) are still
  unauthenticated; global enforcement, browser session + CSRF, docs
  restriction, and React client alignment are later checkpoints.
- DEV remains LAN-reachable without FastAPI auth by user decision
  (S1.1-B HOLD); firewall protection for 8012 remains UNVERIFIED.
- Signed Telegram actor assertion, Mini App `initData` validation,
  audit actor propagation (still `UNKNOWN`), and credential
  rotation/revocation tooling are not implemented (S2-B+ scope).
- TEST API process is manually launched (no systemd unit); a host
  reboot will not restore it automatically.

### Rollback

- Code: revert the S2-A local commit; no schema or data migration.
- Runtime: remove the four `POCKET_LEDGER_*` auth lines from
  `features/telegram/telegram-test.env` and restart only the TEST
  API process on `127.0.0.1:8013` with the remaining TEST config;
  verify health 200 and database hashes. DEV/Production untouched.

## S2-B - Telegram TEST Financial API Protection

**Date:** 11 Dec 2026
**Verdict:** PASS
**Baseline:** `feature/telegram-miniapp` at
`e9878f30c8a99d17479c75147a0420882ed4c7de`, clean working tree, no remotes
**Executor:** Muse sole executor; GitHub Copilot on HOLD

### Design / isolation

- `app/security/middleware.py` (`TestFinancialAuthMiddleware`, pure
  ASGI) enforces the S2-A principal/permission model on financial
  routes only when the server process is `POCKET_LEDGER_ENV=test` +
  `POCKET_LEDGER_AUTH_MODE=enforce` and the server-side database
  identity is `data/pocket-ledger-telegram-test.db` (otherwise
  protected routes fail closed with 503). Outside that configuration
  the middleware is inert, so DEV/Production behavior is unchanged;
  this is not global enforcement. DEV/Production were not restarted.
- Rejected requests never reach a handler, so no financial write can
  occur. Financial writes were not enabled
  (`POCKET_LEDGER_TEST_WRITES_ENABLED` remains unset; the only live
  credential is the S2-A viewer `svc:telegram-test`, which receives
  403 on mutations). Bot was not started; no schema/React/financial
  business-logic change; Telegram still never touches SQLite directly.
- Telegram client credential resolution: environment variable first,
  then the ignored mode-`600` `telegram-test.env` beside
  `features/telegram/service_auth.py`. No credential in logs, no
  client-supplied actor (`X-Actor` rejected with 400).

### Route protection matrix (TEST enforce mode)

| Routes | Permission | Viewer | Operator | Admin |
|---|---|---:|---:|---:|
| `GET /health`, `GET /api/v1/health`, `/static/*`, `/ui-shell/*` | public | Yes | Yes | Yes |
| `GET /api/v1/auth/principal`, `/admin-check` | S2-A dependency boundary | per S2-A | per S2-A | per S2-A |
| v1 financial GET (accounts/categories/transactions/analytics/budgets/goals/valuations) | `financial:read` | Yes | Yes | Yes |
| Legacy GET `/api/accounts|categories|transactions|budgets|dashboard|settings` | `financial:read` | Yes | Yes | Yes |
| Web GET `/`, `/transactions*`, `/budgeting`, `/settings`, delete-preview; `POST /transactions/preview` | `financial:read` | Yes | Yes | Yes |
| `GET /api/v1/audit-events`, `GET /api/v1/transactions/{id}/activity`, `/docs`, `/redoc`, `/openapi.json` | `audit:read` | No | No | Yes |
| v1 `POST transactions/expenses|income|transfers|batch`, `liabilities/*`, `valuations`; legacy `POST /api/transactions/*`; web `POST /transactions` | `financial:write` | No | Yes | Yes |
| v1 `PUT/PATCH/DELETE /api/v1/transactions/{id}`; web `POST /transactions/{id}/delete` | `financial:edit_delete` | No | No | Yes |
| v1 account/category create/update/delete; web `POST /settings/*` | `master_data:manage` | No | No | Yes |
| Legacy `POST /api/budgets/periods`; web `POST /budgeting/*` | `budgets:manage` | No | No | Yes |
| Unclassified API GET / unclassified mutation | `financial:read` / `credentials:manage` (default deny) | read only | read only | Yes |

Telegram client usage covered: read `GET /api/v1/accounts`,
`categories`, `analytics/*`, `transactions/history`,
`transactions/{id}` (viewer); write endpoints
`POST /api/v1/transactions/expenses|income|transfers` require
`financial:write` and remain disabled by the write guard.

### Evidence

- EV-S2B-01 Baseline matched S2-A HEAD; health 200 on
  8002/8012/8013; full route inventory classified (v1 40, legacy 13,
  web 31, security probe 2, docs/health/static).
- EV-S2B-02 Security tests
  `pytest tests/test_test_financial_auth.py tests/test_auth_foundation.py -q`
  -> 76 passed: matrix, unauthorized read/mutation 401 (v1, legacy,
  web), invalid 401, expired 401, wrong-environment 403, viewer
  mutation/audit/docs 403, operator write-route authorized (422 on
  invalid payload, no write), DEV/Production-config inertness,
  DB-identity mismatch 503, error-code consistency. Isolated
  in-memory fixtures only.
- EV-S2B-03 Live TEST after TEST-only restart (`127.0.0.1:8013`):
  unauthenticated v1/legacy/web reads and v1/web mutations 401,
  invalid credential 401, viewer v1+legacy reads 200, viewer mutation
  403, viewer audit/OpenAPI 403, health 200. DEV unauthenticated
  `GET /api/v1/accounts` still 200 (unchanged), DEV/Production
  health 200.
- EV-S2B-04 Authenticated Telegram client reads against live TEST
  succeeded (accounts/categories/history/financial-position;
  counts only recorded, no financial values in evidence).
- EV-S2B-05 Regression: backend `pytest tests/ -q` -> 333 passed;
  Telegram suite -> 32 passed (one initial menu live-read failure
  fixed by credential-file resolution in `service_auth.py`, then
  re-run green). No financial write executed.
- EV-S2B-06 Database hashes unchanged: DEV
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`,
  TEST `04c4ecd46e023f90e2c55bb048a8df0c82da510fd13af69029b3d2e493c8191b`,
  Production `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`.
  No credential values in code/diff.

### Changed files

- `app/security/middleware.py` (new), `app/main.py` (middleware
  registration), `app/security/__init__.py`, `app/security/auth.py`
  (scope docstring)
- `features/telegram/service_auth.py` (credential-file fallback),
  `features/telegram/test_service_auth.py`,
  `features/telegram/test_read_api.py` (live test supplies credential)
- `tests/test_test_financial_auth.py` (new), this log

### Remaining security gaps

- DEV/Production financial routes remain unauthenticated by design;
  global enforcement, browser session + CSRF, and React alignment
  are later checkpoints. DEV LAN exception (S1.1-B) unchanged.
- No operator/admin credential is provisioned live; enabling TEST
  writes later requires a scoped operator credential plus explicit
  write-guard approval. Signed actor assertion, Mini App `initData`
  validation, audit actor propagation (still `UNKNOWN`), and
  credential rotation/revocation remain open.
- TEST API process is manually launched (no systemd unit).

### Rollback

- Revert the S2-B local commit and restart only the TEST API process
  on `127.0.0.1:8013` with the existing TEST env file; S2-A probe
  protection remains. Or set `POCKET_LEDGER_AUTH_MODE=disabled_local`
  in the TEST runtime env and restart TEST only (probe also turns
  off). Verify health 200 and database hashes; DEV/Production
  untouched either way.

## TG-UX-01 - Telegram IDR Currency Formatting

**Date:** 11 Dec 2026
**Verdict:** PASS
**Baseline:** `feature/telegram-miniapp` at
`d7f8775ae2a642365a5c1dbd8cb801256d22358c`, clean working tree.
One Telegram bot process was running for the S3-A read-only UAT with
process-level `POCKET_LEDGER_TEST_WRITES_ENABLED=0`; writes remained
disabled and DEV/Production were not restarted or modified.

### Formatting standard

- Shared presentation-only formatter
  `features/telegram/formatting.py::format_idr`:
  `1487500 -> Rp1.487.500`, `510000 -> Rp510.000`,
  `977500 -> Rp977.500`, `12500 -> Rp12.500`,
  `-12500 -> -Rp12.500`, `0 -> Rp0`.
- Decimal-safe (int/Decimal/str; float via `str()`), fractional
  values keep sen precision (`Rp12.500,50`), missing/invalid amounts
  render `Rp-` instead of raising. Numeric API payloads and financial
  calculations are unchanged; the existing web `format_idr` in
  `app/web.py` was deliberately not touched.
- Applied in `features/telegram/menu.py` to Check Balance, Accounts,
  Monthly Summary (income/expense/surplus), Recent Activity lines and
  buttons, Transaction Details amount, wizard review preview
  (expense/income/transfer), and the confirmation message. Both
  reply-keyboard text paths and inline-callback paths are covered.

### Evidence

- EV-TGUX-01 `pytest features/telegram/test_formatting.py
  test_bot.py test_menu.py test_read_api.py test_wizard.py
  test_write_api.py test_service_auth.py -q` -> 56 passed, including
  positive/negative/zero/large/Decimal/invalid cases and mocked
  Check Balance + Accounts rendering (`Rp1.487.500`, `-Rp12.500`,
  `Rp510.000`). Existing navigation and read-only API integration
  tests remained green.
- EV-TGUX-02 Health 200 on 8002/8012/8013; database hashes
  unchanged: DEV
  `56e83f94fe37584d0e005b364b3f88c2842e6fba56017dafaaf7b04c9183c8cf`,
  TEST `04c4ecd46e023f90e2c55bb048a8df0c82da510fd13af69029b3d2e493c8191b`,
  Production `c3d86a3f1e5d42e4e34c782742d06a65a3a2a4808361f28f5c603094f81e6da7`.
  No financial write, schema, React, API-contract, or DEV/Production
  change.

### Changed files

- `features/telegram/formatting.py` (new),
  `features/telegram/test_formatting.py` (new),
  `features/telegram/menu.py`, this log.

### Rollback

- Revert the TG-UX-01 local commit and restart only the Telegram bot
  process (writes override `=0`) if it is running.

## S3-A UAT Closure Reconciliation + TG-UX-03 Navigation

**Date:** 11 Dec 2026
**Baseline:** `feature/telegram-miniapp` at
`e942c0c26a7dc608ef20894afbdf073dabe094c7`, clean working tree.
Exactly one bot process running with process-level
`POCKET_LEDGER_TEST_WRITES_ENABLED=0` (runtime file still contains
`=1` and was not modified; bot must not be started without the
override). Health 200 on 8002/8012/8013; database hashes unchanged
(DEV `56e83f94…`, TEST `04c4ecd4…`, Production `c3d86a3f…`).

### Batch A - UAT evidence reconciliation (read-only)

User-provided real-client observations: `/start` responds, Main Menu
appears, Balance `Rp1.487.500`, Accounts `Rp510.000` + `Rp977.500`,
Monthly expense `Rp12.500`, Recent Activity shows TEST transactions,
Cancel responds, Back returns to Main Menu.

Authenticated FastAPI TEST comparison matched exactly:
available/net worth `Rp1.487.500`; accounts TGB-TEST Bank
`Rp510.000`, TGB-TEST Cash `Rp977.500`; monthly income `Rp0`,
expense `Rp12.500`, surplus `-Rp12.500`; history total 2
(TRANSFER, EXPENSE).

Gate verdicts (missing evidence is HOLD, never silently PASS):

- LIVE-02: **HOLD** - `/start` + Main Menu observed; real `/help`
  response evidence missing.
- LIVE-03: **HOLD** - Main Menu/Back/Cancel observed; stale-callback
  and unauthorized-user real-client evidence missing (automated
  tests cover both, but that is not client evidence).
- LIVE-04: **HOLD** - Accounts/Balance/Monthly/Recent values match
  the authenticated TEST API exactly; empty/error-state client
  evidence missing.

### Batch B - TG-UX-03 navigation improvement

Precondition met for the affected navigation functionality
(Back/Cancel/Main Menu observed working in the real client).

- `/start` sends one message with the persistent reply keyboard
  (primary navigation); the duplicate inline Main Menu message was
  removed. Inline keyboards are contextual on later screens.
- Back/Main Menu edit the existing message in place; if editing
  fails, nothing extra is sent (no unbounded duplicate menus, no
  aggressive message deletion).
- Read-only context keyboard is Back + Main Menu (Cancel removed);
  Recent Activity also offers Back + Main Menu. Transaction wizard
  keyboards keep Cancel; legacy `action:cancel` callbacks from old
  messages still work.
- Duplicate callback queries are processed once
  (`Already processed.`); stale buttons (message older than the
  10-minute callback TTL) answer `This button has expired.` and edit
  back to Main Menu. Authorized-user + private-chat restrictions and
  IDR formatting preserved; financial payloads/logic untouched.

### Batch C - Validation evidence

- EV-TGUX03-01 Telegram navigation/formatting/bot/menu/read/wizard/
  write/service-auth + auth foundation + TEST financial auth tests
  -> 140 passed, including new `test_navigation.py` (no-Cancel
  read-only, wizard Cancel kept, persistent reply keyboard, Back
  edits in place, duplicate processed once, stale expiry, edit
  failure sends nothing, unauthorized/group rejection).
- EV-TGUX03-02 Backend regression `pytest tests/ -q` -> 333 passed.
- EV-TGUX03-03 No financial write executed; write guard remained
  disabled in the running bot process; DEV/Production unchanged;
  database hashes unchanged (above).

### Changed files

- `features/telegram/menu.py`, `features/telegram/bot.py`,
  `features/telegram/test_navigation.py` (new),
  `features/telegram/test_menu.py` (unique query id per tap),
  this log.

### Open items

- Real-client evidence still required to close LIVE-02 (`/help`),
  LIVE-03 (stale callback, unauthorized user), LIVE-04
  (empty/error states). Re-run those taps after the TG-UX-03 bot
  restart; stale test = tap a button on a message older than
  10 minutes.
- `.env.telegram.local` write flag `=1` remains a standing risk;
  fixing it is a separate explicit decision.

### Rollback

- Revert the TG-UX-03 local commit and restart only the Telegram bot
  process with `POCKET_LEDGER_TEST_WRITES_ENABLED=0`.

## LIVE-03-C01 - Stale Callback Investigation

**Date:** 11 Dec 2026
**Baseline:** `feature/telegram-miniapp` at
`b7c811defdf56053826fa3b8f1fabd26978dae6c`, clean. One bot process
running since the TG-UX-03 restart; no bot restart during diagnosis.
Runtime log contained no per-callback records, so callback receipt
could not be proven or disproven from logs alone.

### Reproduction (isolated fixtures)

- Valid callback: answered + edited once.
- Stale callback (>10 minutes) whose Main Menu edit fails with
  Telegram "message is not modified": the only feedback was
  `query.answer("This button has expired.")` with `show_alert`
  unset, i.e. a transient toast; the edit failure was swallowed by
  the safe-edit fallback. Net visible effect can be zero.
- Duplicate callback: processed once, second answer was also a
  plain toast.
- Unauthorized callback: rejected, plain toast only.

### Root cause

Category D/E (feedback not visible), verified by fixture
reproduction, not guessed: stale/duplicate/invalid/unauthorized
feedback used non-alert callback toasts, and the stale Main Menu
edit is a no-op when the message already shows Main Menu. There is
no evidence the callback was unreceived or expiration was bypassed;
the stale branch demonstrably runs in fixtures.

### Correction (Telegram-only, smallest fix)

- Stale, duplicate, invalid, and unauthorized callbacks now answer
  with `show_alert=True` (visible popup) and an icon prefix
  (⏰/ℹ️/⚠️/🚫). Wizard expired/incomplete/already-confirmed,
  writes-disabled, and submission-failed answers also alert.
- Stale validation uses the freshest of message `date`/`edit_date`,
  so a recently edited message is not falsely stale.
- Sanitized callback outcome logging added
  (`callback outcome=stale|duplicate|invalid|unauthorized`,
  data prefix only; no user IDs, no tokens).
- Inline button icons added at user request: ➕ Add Transaction,
  💰 Check Balance, 📊 Monthly Summary, 🧾 Recent Activity,
  🏦 Accounts, ⚙️ Settings, 🏠 Main Menu, ⬅️ Back; wizard
  💸 Expense, 💵 Income, 🔁 Transfer, ✅ Confirm,
  🔒 Confirm (disabled), ✏️ Edit, ❌ Cancel. Reply-keyboard labels
  intentionally unchanged so text routing stays exact.
- Financial logic, payloads, DEV/Production, and schemas untouched.

### Validation evidence

- EV-LIVE03C01-01 Telegram suite + auth foundation + TEST financial
  auth tests -> 142 passed, including new regressions: stale with
  not-modified edit still alerts visibly; recently edited old
  message is not stale; duplicate processed once; unauthorized and
  group callbacks rejected with alert.
- EV-LIVE03C01-02 No financial write executed; DEV/TEST/Production
  unchanged (hashes verified at handover).

### Open items

- Real-client retest still required: tap a >10-minute-old inline
  button and confirm the ⏰ alert popup; that evidence closes the
  stale part of LIVE-03. Unauthorized-client and LIVE-02 `/help`,
  LIVE-04 empty/error evidence remain open.

### Rollback

- Revert the LIVE-03-C01 local commit and restart only the Telegram
  bot process with `POCKET_LEDGER_TEST_WRITES_ENABLED=0`.

## TG-UX-04 - Unified Telegram Button Labels

**Date:** 11 Dec 2026
**Baseline:** `feature/telegram-miniapp` at
`9edb037b2594f830e7e518b38a2453eaed035c80`, clean working tree.

### Routing assessment

- Only text route: `MessageHandler(TEXT & ~COMMAND, menu_text)`.
- Exact-text dependencies were `MAIN_LABELS` membership plus label
  comparisons inside `menu_text`; authorization is checked before
  routing, group chats denied.
- Wizard amount/description states consume free text before menu
  routing and were left untouched.
- Inline callbacks route by `callback_data`, unaffected by labels.

### Implementation

- Centralized `MENU_ITEMS` in `features/telegram/menu.py`:
  (plain label, icon, callback_data). Reply and inline keyboards
  render identical icon labels: ➕ Add Transaction,
  💰 Check Balance, 📊 Monthly Summary, 🧾 Recent Activity,
  🏦 Accounts, ⚙️ Settings.
- `normalize_menu_text()` maps icon labels, legacy plain labels,
  and icon-spacing variants to the plain label; unknown text keeps
  the existing safe "Unknown menu action" response. No duplicate
  routing logic; financial payloads/logic, IDR formatting, write
  guard, and authorization unchanged.

### Validation evidence

- EV-TGUX04-01 Telegram suite + auth foundation + TEST financial
  auth tests -> 146 passed, including new tests: reply/inline label
  consistency, icon + legacy normalization for every menu item,
  emoji and legacy text routing to the same handler, unknown text
  safe, unauthorized/group emoji text denied; existing stale alert,
  duplicate prevention, wizard Cancel, Back/Main Menu, IDR
  formatting, and read-only integration tests remain green.
- EV-TGUX04-02 No financial write executed; DEV/TEST/Production
  database hashes and service health verified unchanged at
  handover.

### Verdict

- TG-UX-04: **PASS**. Rollback: revert the TG-UX-04 local commit
  and restart only the Telegram bot with
  `POCKET_LEDGER_TEST_WRITES_ENABLED=0`.

## TG-OPS-01 - Safe Telegram Bot Lifecycle Management

**Date:** 11 Dec 2026
**Baseline:** `feature/telegram-miniapp` at
`93e03888b4153c19e934b99816c4bd515252d274`, clean working tree.

### Runtime discovery (read-only)

- Bot was a manual Muse `setsid` process (PPID 1, user `raspi`),
  entry `.venv/bin/python -m features.telegram.bot`, env from
  mode-600 `.env.telegram.local` loaded with `override=False` plus
  process writes override `=0`; log appended to
  `/home/raspi/pocket-ledger-telegram-bot.log`.
- TEST API dependency `127.0.0.1:8013` is a separate manual process
  and is not managed by this lifecycle. DEV 8012 / Production 8002
  untouched.
- User systemd is available and linger is enabled; the user journal
  is not readable on this host, so unit output appends to the
  existing bot log file.

### Implementation

- User unit `deploy/systemd/pocket-ledger-telegram-test.service`
  installed to `~/.config/systemd/user/`: writes disabled via unit
  environment (wins over the env file), `Restart=on-failure`,
  SIGINT shutdown, no secrets, no listening port,
  `NoNewPrivileges`/`PrivateTmp`.
- Helper `scripts/telegram_bot.sh`
  (install/status/start/stop/restart/enable/logs/health) targets
  only this unit and refuses start/restart while a foreign bot
  process exists. Full runbook: `docs/telegram/BOT_LIFECYCLE.md`.

### Validation evidence

- EV-TGOPS01-01 Guard proven: start refused (exit 1) while the
  manual bot was running; no duplicate poller created.
- EV-TGOPS01-02 Stop/start/restart cycle via helper: exactly one
  bot PID after each operation, restart replaced the PID, stop left
  zero bot processes; unit enabled for boot auto-start after
  single-instance validation passed.
- EV-TGOPS01-03 Running process environ shows
  `POCKET_LEDGER_TEST_WRITES_ENABLED=0`; health 8013/8012/8002 =
  200; database hashes unchanged; no secret pattern in log tail.
- EV-TGOPS01-04 Telegram regression suite green (see commit).
- HOLD: real-client `/start` after systemd restart not yet
  evidenced by the user; automated/process evidence only.

### Rollback

- `systemctl --user disable --now
  pocket-ledger-telegram-test.service`, remove the installed unit,
  `daemon-reload`; manual start only with writes override `=0`.

## TG-SPRINT-01 Batch 1 - TG-UX-05 Welcome/Help/Balance

**Date:** 11 Dec 2026. Baseline `a8d5475…`, clean.

- Option B welcome message implemented verbatim as `START_TEXT`
  (💰 Welcome, ✨ actions, 🧪 TEST MODE, 👇 tap a button).
- `/help` improved: commands, button guide with icons, explicit
  TEST-mode read-only status.
- Balance hierarchy (text + callback paths): 💰 Your Balance,
  Available amount, Tracked net worth, 🧪 TEST MODE - read only.
  Settings/preview bodies carry the same TEST-mode clarity.
- Keyboard labels, routing, authorization, IDR formatting
  preserved. EV-TGUX05-01: Telegram suite 70 passed.
- Rollback: revert this commit, restart bot via helper script.

## TG-SPRINT-01 Batch 2 - TG-CFG-01 Writes Disabled by Default

**Date:** 11 Dec 2026.

- Configuration precedence verified: systemd unit environment >
  `.env.telegram.local` (bot loads with `override=False`) > code
  default. Missing/invalid write flag means disabled; only explicit
  `1` enables (`writes_enabled()` centralized in
  `features/telegram/write_api.py`, used by menu + write guard).
- Local runtime config `.env.telegram.local` changed from
  `POCKET_LEDGER_TEST_WRITES_ENABLED=1` to `=0` (mode 600 kept;
  file is ignored, not committed). The standing restart risk from
  S3-A is closed: no layer defaults to enabled anymore.
- EV-TGCFG01-01: writes-default tests (missing/0/yes disabled, 1
  enabled); Telegram + TEST financial auth suites 130 passed.
- EV-TGCFG01-02: live viewer mutation probe 403, unauthenticated
  401, TEST DB hash unchanged; bot restarted via systemd helper,
  process environ writes `=0`, health 8013/8012/8002 = 200.
- Rollback: revert commit; runtime config stays `=0` unless a
  controlled UAT explicitly enables it for one process.

## TG-SPRINT-01 Batch 3 - S2-C Trusted Actor Attribution

**Date:** 11 Dec 2026.

### Impact assessment

- `audit_events` already has `actor`, `source`, and
  `correlation_id` columns: **no schema change, no migration**.
- Middleware already authenticates the principal server-side and
  rejects client-supplied `X-Actor`. Financial service semantics
  unchanged; DEV/Production enforcement unchanged (no principal
  context there, attribution stays `UNKNOWN`).

### Implementation

- New `app/security/context.py`: context-variable principal,
  `audit_actor()` / `audit_correlation_id()` helpers.
- TEST middleware sets/resets the trusted principal around the
  downstream app call.
- Audit creation in transaction/functional services now records
  actor = principal subject and correlation ID from context;
  existing `source` values retained.

### Validation evidence

- EV-S2C-01: new isolated tests (UNKNOWN without principal;
  subject + correlation with principal; context reset) plus auth
  foundation, TEST financial auth, and transaction suites:
  111 passed.
- EV-S2C-02: TEST API restarted to load S2-C code; health 200,
  unauthenticated accounts 401, viewer accounts 200, database
  hashes unchanged. No financial write performed.
- Rollback: revert this commit and restart TEST API only.

## TG-SPRINT-01 Batch 4 - S2-D Idempotency Assessment: HOLD

**Date:** 11 Dec 2026.

- Existing idempotency is bot-side in-memory only
  (`TestWriteIdempotency` dict): lost on bot restart, no payload
  conflict detection, no concurrent-request safety, backend does
  not own enforcement.
- No idempotency table/column exists in the schema (accounts,
  categories, budgets, savings goals, transactions, items,
  movements, balance corrections, valuations, audit events).
- Durable, atomic, backend-owned idempotency therefore requires a
  database migration (new additive idempotency records table with
  unique key, payload hash, and transaction reference, written in
  the same transaction as the financial record).
- Per sprint rules: **STOP with HOLD and request approval** for the
  migration. No schema change was made.
- Consequences: Batch 5 (TG-FIN-01) and Batch 6 (TG-FIN-02)
  preconditions are not met and remain HOLD; Batch 7 financial UAT
  cannot run. Financial writes remain disabled everywhere.

## TG-SPRINT-01 Batch 4 - S2-D Durable Idempotency: PASS

**Date:** 11 Dec 2026. Migration approved by Alex.

- Additive Alembic revision `d5e6f7a8b9c0` creates
  `idempotency_records` (unique key, operation, payload SHA-256,
  actor, transaction FK, created_at). Applied **TEST-only**
  (`data/pocket-ledger-telegram-test.db`, pre-migration backup
  taken, 2 existing transactions intact); DEV/Production database
  hashes unchanged and migration not applied there.
- Backend owns enforcement: expense/income/transfer services accept
  an idempotency key, insert the record first inside the same DB
  transaction as the financial record + audit event (atomic commit
  or rollback together). Same key + same payload replays the
  original transaction ID; same key + different payload raises
  conflict (API 409); concurrent duplicates resolve to the winner
  via the unique constraint.
- API: optional `Idempotency-Key` header on POST
  expenses/income/transfers. Bot sends its confirmation key as the
  durable key (in-memory cache remains only as a fast path).
- EV-S2D-01: isolated tests - replay no duplicate, conflict
  rejected, validation rollback leaves no record and key reusable,
  4-thread concurrent transfer creates exactly one transaction,
  file-DB restart replay returns original ID: 5 passed.
- EV-S2D-02: regression idempotency + transactions + actor +
  TEST auth + Telegram suites: 170 passed. TEST API restarted,
  health 200, viewer read 200, no financial write performed.
- Rollback: revert commit; TEST DB `alembic downgrade c84a1f2d3b4e`
  or restore pre-migration backup.

## TG-FIN-C01 Reconciliation + TG-FIN-C02 Corrective Fix

**Date:** 11 Dec 2026.

### Reconciliation (read-only)

- Tx 3 EXPENSE Rp1.000 from TGB-TEST Bank; Tx 4 TRANSFER Rp1.000
  Bank -> Cash; each exactly once. Balances Cash Rp978.500, Bank
  Rp508.000, total Rp1.486.500, 4 transactions.
- Audit actor `svc:telegram-test-operator` with correlation ID;
  exactly one idempotency record per transaction. DEV/Production
  hashes unchanged.
- Income failed with "No TEST categories are available" because the
  TEST seed contained only one EXPENSE category and zero INCOME
  categories; wizard filtering and income business rules are
  correct. Seed gap, not a code bug.
- Confirmation finding: the confirmation key embedded the numeric
  user ID and per-tap callback query ID, so a double-tap could use
  different durable keys and duplicate.

### Corrective fix

- UAT write window closed first: manual writes=1 bot stopped,
  systemd bot restored with writes `=0`, exactly one PID.
- Wizard confirmation key is now a session-scoped UUID (stable
  across double-taps, no user/callback identifiers); confirmation
  is claimed before submit and released on failure so retry reuses
  the same durable key.
- Admin credential `svc:telegram-test-admin` provisioned
  (hash server-side, token mode-600 ignored file); INCOME category
  `TGB-TEST Income` (id 2) seeded in TEST via authenticated API.
- EV-TGFINC02-01: Telegram suite 72 passed including session-key
  uniqueness/format test; income category list verified via API;
  DEV/Production hashes unchanged.
- Rollback: revert commit; category seed can be deactivated via
  admin API if required.

## TG-SPRINT-01 Batch 5-6 UAT Closure

**Date:** 11 Dec 2026.

- Real-client UAT evidence (screenshots): Income wizard amount ->
  account TGB-TEST Bank -> category TGB-TEST Income -> description
  -> review -> Confirm. Earlier 13:55 Balance response traced to a
  Check Balance action, not the amount handler; no transaction was
  committed by that event.
- EV-TGFIN-01: Tx 5 INCOME Rp1.000 created exactly once despite
  double-tap instruction; balances Cash Rp978.500, Bank Rp509.000,
  total Rp1.487.500; 5 transactions total.
- EV-TGFIN-02: Idempotency records exactly one per UAT transaction
  (EXPENSE tx3, TRANSFER tx4, INCOME tx5); income key is the
  32-char session UUID. Audit actor operator with correlation.
- Batch 5 (expense+income) PASS; Batch 6 (transfer) PASS.
  Batch 7 final UAT remains partial: /help, stale alert, unauthorized,
  empty/error states still lack real-client evidence.
- UAT write window closed: manual bot stopped, systemd bot restored
  writes `=0`, exactly one PID, health 200, DEV/Production hashes
  unchanged.

## TG-UX-06 Presentation Polish + Batch 7 Closure

**Date:** 11 Dec 2026.

- Real-client Batch 7 evidence received: /help, stale-button alert
  popup, Monthly Summary (Income Rp1.000, Expense Rp13.500,
  Surplus -Rp12.500), Recent Activity #5-#1, Accounts
  (Bank Rp509.000, Cash Rp978.500), Balance Rp1.487.500.
  Batch 7 PASS; unauthorized-client and empty/error states remain
  documented limitations (no second account / no forced fixture).
  TG-SPRINT-01 Batch 1-7 complete.
- Eye-catchy presentation: shared body formatters for Balance,
  Monthly, Recent, Accounts with dividers and status icons
  (🟢/🔴/🔁/📈/📉), review and confirmation polish, help sections.
  Labels, routing, authorization, and financial logic unchanged.
- Telegram suite green after assertion updates; bot restarted via
  systemd writes `=0`; health 200.

## Production Gate 1 - Backup

**Date:** 11 Dec 2026.

- `scripts/backup_production.py`: SQLite online backup API from
  Production DB to `~/pocket-ledger-backups/` (dir 700, file 600),
  integrity check, retention newest 14.
- User systemd `pocket-ledger-backup.timer` enabled, daily 02:30
  WIB + randomized delay, Persistent=true.
- EV-GATE1-01: first scheduled-path backup created
  `pocket_ledger-prod-20261211-143753.db`; restore test to /tmp
  passed integrity ok and table counts matched Production
  (15 tables); health 8002/8012/8013 = 200.
- Next run shown by systemd timer list. Off-device copy remains
  an open improvement (backups currently on same Pi/SD card).

## 2026-12-11 Mini App foundation (TEST)
- Alex chose Tailscale Funnel (free) over Cloudflare Tunnel for Mini App HTTPS.
- Backend `app/api/miniapp.py`: GET /api/miniapp/summary validates raw Telegram initData HMAC + auth_date freshness (1h) + numeric allowlist; read-only; edit_token stripped. Middleware public prefixes /miniapp/ + /api/miniapp/ (own auth boundary).
- Frontend: balance/accounts/recent activity, telegram-web-app.js, vite base /miniapp/, dist served by TEST API 8013.
- Verified: signed initData summary 200 (Rp1.487.500, 5 tx), no-auth 401, /miniapp/ 200, security+telegram tests 131 passed, DEV/Production DB hashes unchanged, health 8002/8012/8013 200. DEV process not restarted (still pre-MiniApp code).
- BLOCKED: Funnel not enabled on tailnet; Alex must enable via Tailscale admin link, then `tailscale funnel --bg 8013` + BotFather menu button.

## 2026-12-11 Mini App Fase 1-3 + wizard fix
- Fase 1 read parity (budget/monthly/goals) commit 6d92c82; 500 fix cycle_count 9767e68 (lesson: signed end-to-end validation before commit/report).
- Fase 2 write parity 8bd3c13: POST /api/miniapp/transactions + form-data, idempotency verified double-submit single tx; writes flag enabled on TEST API only via systemd override.
- Fase 2b delete ff9d8b0: DELETE endpoint + UI; fixed FK bug deleting idempotency records with transaction.
- Fase 3 settings eb684ed: add category/account endpoints + UI; signed create category verified.
- Wizard review keyboard text-button bug fixed 96cbbd6/43726c3 (Confirm disabled callback).
- Alex target: Production go-live 25 Dec 2026, web kept. Open: UAT Mini App writes, Fase 4 bridge (master data waiting Alex), backup off-device, edit tx, actor assertion, multi-user.

## 2026-12-11 Production master data wipe + cleanup
- Alex decision: clear all Production master/data to zero instead of seeding list. Fresh backup pocket_ledger-prod-20261211-165212.db (integrity ok) before wipe; 123 rows deleted across all tables except alembic_version (c84a1f2d3b4e kept), integrity ok, accounts API [], health 8002/8012/8013 200.
- Cleanup: removed restore-test/, .pytest_cache, __pycache__ (regenerable). Kept node_modules (frontend 202M + telegram 110M, regenerable via npm ci but needed for builds), frontend/ React candidate (served /ui-shell), root package.json/assets (Tailwind build for web UI).
- Bot Production: recommendation separate prod bot token, keep dev bot for TEST.

## 2026-12-11 DEV trial gate (Alex decision)
- Finish DEV, trial and error until ready, only then Production. Prod bot @pocket_ledger_prod_bot live (writes enabled, DB empty zero, idempotency migrated, image current) but go-live held until DEV ready gate passes; target still 25 Dec 2026.
- Mini App initData accepts dev+prod bot tokens (b297109). Bot mode label PRODUCTION/TEST (42af7f2).
- Full test suite: 412 passed (backend + telegram) 11 Dec 2026.

## 2026-12-11 Production GO-LIVE (evening)
- Alex approved parallel prod track with validation gate: only
  validated code to prod. Full suite green (411 + known clean-TEST
  read_api failure proven green after seed), backup integrity ok,
  Docker image rebuilt from clean commit 2dc69ce, Mini App writes
  enabled in Production (c253675), gates PASS: health 200,
  /miniapp/ 200, no-auth 401, signed prod form-data 49 categories
  writes_enabled True.
- Master categories in Production: 12 parents + 37 subcategories
  (Salary income, rest expense), backup before insert.
- Funnel switched TEST :8013 -> Production :8002 11 Dec 2026
  ~22:05 WIB; public Mini App 200, no-auth summary 401. Rollback:
  funnel back to :8013. Accounts/budget default empty awaiting
  Alex setup; transactions 0 at switch.
- Environment badge fix b0fc4d5: badge from API environment
  (production/test), deployed to prod with backup+health+auth
  gates PASS, signed prod environment=production.
- Soak check 11 Dec 2026 ~22:13 WIB: prod container healthy,
  prod health/miniapp 200, TEST API 200, prod+dev bot services
  active, backup timer next 12 Dec 02:31 WIB, Funnel -> :8002,
  prod bot log 0 errors, docker log 0 errors (3h).
- Open: Alex prod setup + first transaction, DEV UAT verdict,
  soak, freeze.
