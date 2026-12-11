# S1 Security Foundation Design

**Date:** 11 Dec 2026
**Status:** Design approved for staged implementation; S2-A authentication foundation implemented 11 Dec 2026 (see section 12). Global enforcement still requires separate approval.
**Baseline:** `feature/telegram-miniapp` at
`3e511bb26ba0536a49211dbb7a3df504b0c56ab2`
**Executor:** Muse is the sole active writer; GitHub Copilot is on HOLD.

## 1. Purpose and non-goals

S1 defines the security foundation for Pocket Ledger without changing
networking, Caddy, Production configuration, financial logic, React,
database schema, or Telegram runtime behavior.

Non-goals for S1:

- No authentication implementation.
- No systemd, Caddy, firewall, or Tailscale modification.
- No Production configuration change.
- No DEV or Production database mutation.
- No Telegram bot startup or LIVE integration.
- No multi-tenancy or isolated-ledger implementation.
- No financial service rewrite.

## 2. Current boundary evidence

| Surface | Current listener | Authentication | Main risk |
|---|---|---|---|
| Production FastAPI | `127.0.0.1:8002` | None in FastAPI | Caddy exposes it to LAN |
| Production Caddy | LAN TCP 80 | No basic/forward auth found | Any LAN client can reach app |
| DEV FastAPI | `0.0.0.0:8012` | None | Full DEV API/UI on LAN |
| Telegram TEST FastAPI | `127.0.0.1:8013` | None in FastAPI | Local process can bypass bot allowlist |
| Telegram bot | Not started in S1 | Numeric ID + private chat | Identity not propagated to FastAPI |
| Telegram Mini App | Foundation only | No `initData` validation | Browser identity is unauthenticated |
| React candidate | Same-origin `/api/v1` calls | None | Cookie/CSRF handling not yet designed in client |
| Server-rendered web | HTML/HTMX forms | None | No session or CSRF boundary |

OpenAPI evidence at baseline:

- Production: 81 operations, 0 secured, no security schemes.
- DEV: 83 operations, 0 secured, no security schemes.
- Telegram TEST: 83 operations, 0 secured, no security schemes.
- Legacy `/api/*`, versioned `/api/v1/*`, and web routes share one
  FastAPI application and one database-session dependency.
- The only common dependency is `get_session_factory()`.

Route inventory evidence:

- Legacy API: accounts, budgets, categories, dashboard, settings, and
  transactions routers.
- V1 API: 21 GET, 9 POST, 5 PATCH, 1 PUT, and 3 DELETE operations.
- Web UI: 7 GET and 25 POST routes.
- React consumes `/api/v1/*` with same-origin `fetch`.
- Telegram Python consumes `/api/v1/*` through loopback TEST clients.
- Telegram Mini App currently calls only `/api/v1/health` and does not
  expose or validate Telegram `initData`.

## 3. Threat model

Assets:

- Financial records, balances, budgets, goals, and audit history.
- DEV, TEST, and Production SQLite databases.
- Telegram bot credential and allowlist configuration.
- Future session, service, and signing credentials.
- Availability and integrity of the Raspberry Pi services.

Actors:

- Authorized household administrator.
- Authorized Telegram user with a limited role.
- Unauthorized LAN device or compromised LAN client.
- Unauthorized Telegram user or group participant.
- Local process or local user able to reach loopback services.
- Browser attacker attempting cross-site form submission.
- Future tailnet device that is enrolled but not authorized for Pocket
  Ledger.

Security invariants:

1. Network reachability is never user authorization.
2. Every financial read or mutation requires an authenticated principal.
3. Every mutation requires an explicit role permission.
4. Telegram identity is accepted only from Telegram-authenticated data,
   never from username, `initDataUnsafe`, or a client-supplied actor.
5. TEST credentials and TEST writes can never authorize Production.
6. Audit actor and source come from the authenticated principal and
   channel, never from request payload fields.
7. Missing or invalid security configuration fails closed outside an
   explicitly approved local-development mode.

## 4. S1-B — DEV containment design

### Target state

- DEV Uvicorn binds `127.0.0.1:8012`.
- Telegram TEST remains `127.0.0.1:8013`.
- Production FastAPI remains `127.0.0.1:8002`.
- Caddy remains Production-only and must not gain DEV or TEST routes.
- Remote DEV access uses one of:
  - SSH local forwarding from the administrator workstation; or
  - Tailscale Serve/private proxy restricted by tailnet ACL to the
    administrator device and, where available, administrator identity.
- DEV must not simply bind to the Tailscale interface while FastAPI
  authentication is absent. Tailnet enrollment alone is too broad.
- After loopback binding is verified, remove any firewalld LAN rule for
  TCP 8012.

### LAN development exception

Direct LAN DEV preview is a documented dependency. If it must remain
temporarily:

- Restrict TCP 8012 by firewall source address to the administrator
  device.
- Record an expiry date and owner for the exception.
- Treat the exception as accepted risk, not as the target design.
- Remove the exception when loopback plus SSH/Tailscale access works.

### Migration sequence for a future operations checkpoint

1. Record current unit, listener, firewall, health, and DB hashes.
2. Prove SSH forwarding or ACL-restricted Tailscale access to a loopback
   test service.
3. Change only the DEV unit host to `127.0.0.1`.
4. Restart only `pocket-ledger-dev.service`.
5. Verify DEV is absent from LAN, present on loopback, and healthy
   through the approved remote-access path.
6. Verify Production and TEST health and unchanged DB hashes.
7. Remove the DEV LAN firewall rule after successful verification.

### Rollback

Restore the DEV unit host to `0.0.0.0`, restore the prior firewall rule
only if one existed, restart only the DEV service, and verify listener,
DEV health, Production health, TEST health, and DB hashes. Rollback
must be recorded as a temporary exposure exception.

## 5. S1-C — FastAPI principal and role design

### Recommended foundation

Use FastAPI-native authentication rather than relying only on Caddy.
Caddy basic auth would not provide a reliable application principal,
role model, CSRF boundary, Telegram actor propagation, or consistent
legacy/v1/web enforcement.

Initial implementation should avoid a database schema change:

- One configured household administrator credential.
- Password stored only as a strong password hash in ignored runtime
  configuration.
- Role assignments stored in ignored runtime configuration.
- Service credentials stored as hashes where verification permits, or
  in mode-`600` ignored runtime files where a signing secret is needed.
- No credential, password hash, token, or numeric Telegram ID in Git,
  logs, reports, or activity documentation.

A future multi-user checkpoint may move users, sessions, and role
assignments into the database. That is not S1 and is not multi-tenancy.

### Principal model

Every authenticated request resolves to an immutable principal:

```text
Principal
  subject: stable internal identifier
  display_name: non-sensitive label
  roles: viewer | operator | admin
  auth_method: session | service_assertion | telegram_miniapp
  channel: web | react | api | telegram_bot | telegram_miniapp
  environment: dev | test | production
  session_id: opaque identifier when applicable
  correlation_id: per-request identifier
```

The subject stored in audit events should be stable and pseudonymous
where an external identifier is involved. For Telegram, store a keyed
hash or internal mapped subject, not the raw numeric ID in reports.

### Role permissions

| Capability | Viewer | Operator | Admin |
|---|---:|---:|---:|
| Health | Yes | Yes | Yes |
| Read accounts/categories/history/analytics | Yes | Yes | Yes |
| Create expense/income/transfer | No | Yes | Yes |
| Edit/delete transactions | No | Configurable | Yes |
| Manage accounts/categories | No | No | Yes |
| Manage budgets/goals/settings | No | Configurable | Yes |
| Read audit events | No | No | Yes |
| Manage credentials/roles | No | No | Yes |
| Access OpenAPI docs | No | No | DEV/admin only |

Default policy is deny. A route without an explicit permission mapping
must fail closed in enforcement mode.

### Browser session design

- Login establishes a server-verifiable opaque session.
- Cookie: `HttpOnly`, `SameSite=Lax` or stricter, path `/`, bounded
  expiry, and `Secure` whenever HTTPS is available.
- Session identifier rotates after login and privilege change.
- Logout invalidates the session server-side where session storage
  exists; at minimum, logout clears the cookie and records an audit
  event.
- Login attempts are rate-limited with generic failure responses.
- Password verification uses Argon2id or an equivalent modern password
  hashing function.
- Bootstrap and recovery are local-console procedures, never public
  reset endpoints.

Because Production currently uses LAN HTTP through Caddy, a `Secure`
cookie cannot be assumed until HTTPS or an equivalent private encrypted
path is approved. This limitation must be explicit in implementation
evidence. Tailscale/SSH access is preferred for administrative use.

### CSRF design

Cookie-authenticated mutations require CSRF protection:

- Synchronizer token rendered into server-side forms and HTMX requests.
- React obtains the token from a same-origin authenticated bootstrap
  response or a non-HttpOnly CSRF cookie paired with a required header.
- FastAPI validates token, `Origin`/`Referer` where present, and
  content type for browser mutations.
- Bearer/service-authenticated API calls are exempt from cookie CSRF
  only when no ambient cookie credential is accepted for that route.

React modification is outside S1. The future React checkpoint must
centralize mutation fetches so credentials and CSRF headers cannot be
forgotten by individual pages.

### API authentication design

- Browser React and server-rendered web use the session cookie.
- Non-browser API clients use a scoped bearer credential.
- Bearer credentials are environment-scoped and role-scoped.
- Legacy `/api/*` and `/api/v1/*` enforce the same principal and role
  policy. Legacy routes must not become an authentication bypass.
- `/api/v1/health` may remain public only if it returns no financial,
  configuration, version-sensitive, or database detail.
- `/docs`, `/redoc`, and `/openapi.json` are disabled in Production or
  restricted to admin in DEV.
- Static assets may be public only when they contain no financial data;
  application pages and data APIs require authentication.

### Configuration and fail-closed behavior

Proposed configuration names, values never committed:

```text
POCKET_LEDGER_ENV=dev|test|production
POCKET_LEDGER_AUTH_MODE=disabled_local|observe|enforce
POCKET_LEDGER_ADMIN_PASSWORD_HASH=...
POCKET_LEDGER_SESSION_SECRET=...
POCKET_LEDGER_SERVICE_CREDENTIALS=...
POCKET_LEDGER_TELEGRAM_ASSERTION_SECRET=...
POCKET_LEDGER_ROLE_ASSIGNMENTS=...
```

Rules:

- `disabled_local` is allowed only with loopback binding and explicit
  DEV/TEST environment.
- Production refuses to start or refuses financial routes if auth
  configuration is missing in `enforce` mode.
- `observe` mode may log would-deny decisions during migration, but it
  is not a security boundary and must have an expiry.
- Environment mismatch between credential scope and process environment
  is denied.

## 6. S1-D — Telegram-to-FastAPI authentication design

### Bot long-polling path

The Telegram bot remains the only component that receives Telegram
updates. It first applies the existing numeric-ID plus private-chat
allowlist. The bot token is never sent to FastAPI.

After allowlist authorization, the bot calls FastAPI with two proofs:

1. A scoped service credential proving the caller is the Pocket Ledger
   Telegram bot for the correct environment.
2. A short-lived signed actor assertion proving which authorized
   Telegram subject and role the bot validated.

Assertion claims:

```text
iss = pocket-ledger-telegram-bot
aud = pocket-ledger-api:<environment>
sub = pseudonymous mapped Telegram subject
roles = [...]
channel = telegram_bot
iat, exp, jti
correlation_id
```

FastAPI validates signature, audience, expiry, replay identifier, role,
and environment before constructing the principal. A client-supplied
`actor` field is ignored or rejected.

For TEST, the existing hard-coded loopback URL and TEST-write flag
remain defense in depth, but they are no longer the only boundary.
FastAPI also checks `POCKET_LEDGER_ENV=test` and the expected TEST
database identity before accepting TEST writes.

For future Production Telegram access, a separate Production service
credential, assertion secret, role assignment, and explicit approval
are required. TEST credentials must fail against Production.

### Mini App path

Mini App financial access requires server-side Telegram `initData`
validation:

1. Receive the raw `initData` string over the approved private HTTPS or
   Tailscale path.
2. Parse fields without trusting `initDataUnsafe`.
3. Validate the Telegram HMAC using the bot-token-derived secret on the
   server only.
4. Validate `auth_date` freshness and reject replayed or expired data.
5. Extract the numeric user ID from validated data.
6. Apply the same allowlist and role mapping as the bot.
7. Exchange validated identity for a short-lived Pocket Ledger session
   or signed assertion.
8. Never expose the bot token to the Mini App or browser.

No public HTTPS exposure is authorized by S1. Mini App LIVE remains
blocked until the private transport and identity validation design are
implemented and tested.

### Actor and audit propagation

The authenticated principal, not the Telegram client payload, supplies:

- `actor`: stable pseudonymous subject
- `source`: `TELEGRAM_BOT`, `TELEGRAM_MINIAPP`, `WEB`, `REACT`, or `API`
- `correlation_id`: request-level identifier
- `environment`: DEV, TEST, or Production

S2 may implement propagation into domain services and audit events only
after S1 PASS and explicit implementation approval.

## 7. S1-E — Consumer validation and regression impact

| Consumer | Current behavior | Required design impact |
|---|---|---|
| Legacy `/api/*` | Unauthenticated reads/mutations | Same principal/role policy as v1; deprecate only in separate checkpoint |
| V1 `/api/v1/*` | Unauthenticated reads/mutations | Default-deny route permission map; explicit health exception |
| Server web/HTMX | Forms without session/CSRF | Login, session cookie, CSRF token in forms/HTMX |
| React | Same-origin fetch, scattered mutations | Future centralized client, credentials, CSRF, 401/403 handling |
| Telegram bot | Allowlist, loopback TEST API | Service credential + signed actor assertion |
| Telegram Mini App | Health only, no identity validation | Raw `initData` validation + session/assertion exchange |
| Tests | Fixtures call app/services without auth | Test principals by role; negative auth tests; preserve financial fixtures |
| Health/docs/static | Public | Minimal health; docs admin/DEV only; static data-free only |

Blast radius for future implementation:

- `app/main.py`: middleware, docs exposure, router policy.
- `app/api/dependencies.py`: principal and permission dependencies.
- `app/api/*.py`: route permission declarations.
- `app/web.py` and templates: login, session, CSRF.
- `frontend/src/api/*` and mutation pages: future React checkpoint only.
- `features/telegram/read_api.py` and `write_api.py`: service auth and
  actor assertion headers.
- `features/telegram/authorization.py` and `bot.py`: role mapping and
  assertion creation.
- `features/telegram/src/*`: Mini App identity exchange.
- `tests/` and Telegram tests: authenticated fixtures and negative
  authorization coverage.
- Runtime configuration and service units: environment-scoped secrets,
  auth mode, and DEV bind address in separate approved checkpoints.

Financial domain services should receive an already-authenticated
actor context; they should not parse cookies, Telegram data, or bearer
credentials themselves.

## 8. Implementation sequence after approval

S1 does not authorize these steps. Recommended order:

1. **S1.1 DEV containment operations:** loopback DEV plus SSH/Tailscale
   access and rollback verification.
2. **S1.2 Auth foundation:** principal model, configuration validation,
   session login/logout, CSRF, route permission map, negative tests.
3. **S1.3 Consumer enforcement:** legacy/v1/web enforcement, docs
   restriction, React client alignment in its own checkpoint.
4. **S1.4 Telegram service auth:** bot service credential, signed actor
   assertion, environment/database assertion, TEST-only validation.
5. **S2 Financial accountability:** trusted actor propagation, durable
   idempotency, audit consistency, financial regression.
6. **S3 Telegram LIVE:** only after S2 PASS and explicit authorization.

Each step requires baseline verification, blast-radius review, safe
tests, DB isolation evidence, Markdown evidence, local commit after
PASS, clean-tree verification, and STOP on HOLD/FAIL.

## 9. Rollback plan

Design rollback is documentation-only: revert the S1 documentation
commit if the design is rejected.

Future implementation rollback principles:

- Keep auth enforcement behind an explicit mode during migration.
- Roll back to `observe` only as a temporary incident measure with an
  expiry and recorded risk acceptance.
- Never roll back Production to unauthenticated LAN access silently.
- Session-secret rotation invalidates existing sessions.
- Service-credential rotation is environment-scoped and independently
  revocable.
- DEV network rollback restores the prior bind/firewall state only as a
  temporary exception.
- Database schema rollback is not part of the initial auth foundation
  because S1 recommends configuration-based identity first.

## 10. Decisions required before implementation

1. Should Production remain reachable from the general LAN, or move to
   Tailscale/SSH-only administrative access?
2. Is a single household administrator plus limited Telegram roles
   sufficient for the first implementation?
3. Which Telegram subjects receive viewer, operator, or admin roles?
   Numeric IDs must be supplied through local configuration, not reports.
4. Is direct LAN DEV preview still required, or is SSH/Tailscale access
   acceptable?
5. Should legacy `/api/*` be authenticated and retained, or deprecated
   after consumer migration?

## 11. S1 acceptance criteria

S1 PASS requires:

- Actual baseline verified.
- Current network/auth boundaries evidence-backed.
- DEV containment design preserves an approved development access path.
- Principal, role, session, CSRF, and API auth design defined.
- Telegram bot and Mini App authentication design defined.
- Legacy, v1, web, React, Telegram, and test consumers mapped.
- Regression impact and rollback plan recorded.
- No networking, Caddy, Production, financial logic, React, database,
  or Telegram runtime change.
- Existing safe tests pass and DB hashes remain unchanged.
- Markdown evidence updated and local commit created only after PASS.

## 12. S2-A implementation status (11 Dec 2026)

Implemented additively, without global enforcement: immutable
principal, viewer/operator/admin default-deny permission map,
environment-scoped bearer service credentials stored server-side as
SHA-256 hashes only, explicit authentication errors, secret-free
structured security logging, and TEST-only protected probes
(`GET /api/v1/auth/principal`, `GET /api/v1/auth/admin-check`)
gated by `POCKET_LEDGER_ENV=test`, `POCKET_LEDGER_AUTH_MODE=enforce`,
and server-side TEST database identity. Existing financial endpoints,
browser session/CSRF, signed Telegram actor assertion, Mini App
`initData` validation, and audit actor propagation remain future
checkpoints. Evidence: EV-S2A-01..06 in
`docs/telegram/DEVELOPMENT_ACTIVITY_LOG.md`.
