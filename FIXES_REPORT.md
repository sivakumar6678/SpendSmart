> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart fixes report

The changes are on the local `audit/stabilization` branch in the EMS copy. The original checkout was used as a read-only baseline. Nothing was pushed.

- **Authentication and recovery** — Added required signing configuration, shorter JWT lifetime, invalidation when passwords change, auth throttles, and optional STARTTLS recovery via expiring, hashed, account-scoped codes. Recovery SMTP failures are handled without disclosing whether an address exists in the response.
- **API safety** — Added a CORS allowlist, JSON object and field validation, private caching controls for JSON, and no-sniff handling. Database exceptions no longer travel to the client in the patched handlers.
- **Financial data** — Added fixed-scale amounts and a migration, shared validated amount parsing, and half-open month ranges. Existing API clients continue to receive JSON numbers.
- **Notifications and balances** — Budget and achievement GETs are read-only. UI refreshes explicitly request alert generation. Saving goals recalculate completion and the dashboard uses the server balance. Notification lists retain the existing 50-row window, with a separate full-account unread count.
- **User workflows** — Transaction edit, delete and advanced filtering are available in the existing tables. The dashboard shares initial data through its context and refreshes summaries after changes.
- **Tooling** — Added examples for both environments, kept lockfile installs, fixed lint errors, and removed tracked bytecode from the index.

## Changed areas

| Area | Files |
| --- | --- |
| Backend configuration and security | `backend/app.py`, `backend/config.py`, `backend/.env.example`, `backend/auth_limits.py`, `backend/recovery.py` |
| API, money and schema | `backend/routes.py`, `backend/models.py`, `backend/money.py`, `backend/migrations/env.py`, `backend/migrations/versions/a81d4976b312_use_decimal_money.py` |
| Frontend | `frontend/src/App.jsx`, API service, login and dashboard modules, context, view components, `frontend/.env.example`, package manifest and lockfile |
| Tests | `backend/tests/test_stabilization.py` |
| Setup, docs and generated files | Setup scripts, ignore rules, README, audit, fixes, test and architecture documents, and indexed bytecode removals |

Before release, validate a backup and migration on MySQL, run the browser flows with SMTP configured, and replace browser-persistent bearer tokens with a revocable session design. Document any existing rows with amounts outside the supported decimal range or with more than two fractional digits before migrating a live database.

## Recurring entries increment

Added schedules API, ownership checks, manual record/skip, pause/resume, atomic ledger posting and unique occurrence deduplication. Added a lazy-loaded React page and visibility setting. Migration `c3201d98a412` adds two tables without changing existing ledger records. Tests: 20 passed; frontend lint/build passed. Live MySQL concurrency and browser workflows remain unverified.

## Interior money-journal styling

Carried the homepage palette and typography into dashboard panels, navigation,
forms, dialogs, tables, tabs and progress indicators. Added a decorative note deck
and existing add-income/add-expense links to the overview. Updated chart colors;
chart values and financial calculations are unchanged. Mobile recurring-entry
controls wrap onto their own row. No database changes. Frontend lint/build passed;
visual browser verification remains outstanding.

## Post-audit verification — 2026-12-11

See [FEATURE_VERIFICATION.md](FEATURE_VERIFICATION.md) for the current feature-by-feature
status, repairs and unresolved risks. Earlier completion statements do not supersede
this matrix. See [SPENDSMART_V2_ROADMAP.md](SPENDSMART_V2_ROADMAP.md) for future modules.

This pass added shared financial text/date validation, decoded and re-encoded profile
uploads through Pillow, preserved amount strings on edit, refreshed budget/goal lists
and surfaced notification-read failures. Backend: 22 tests passed, 0 failed; frontend
lint/build passed; dependency compatibility passed. MySQL/live SMTP and authenticated
browser/mobile workflows remain unverified. Production readiness is not claimed.

### Session follow-up

Logout now calls `/api/logout` before clearing the browser token. Revoked JWT IDs
are persisted in `revoked_sessions`; the JWT blocklist check rejects reuse while
other sessions remain valid. Migration head: `d4302e19b523`. The local SQLite DB
was backed up before upgrade. Add an operational cleanup job for expired revocation
rows; never remove unexpired rows. Browser-readable token storage remains unresolved.
Final suite: 22 passed, 0 failed. Final frontend lint/build passed. Flask and Vite
startup smoke returned API 401 (unauthenticated) and frontend 200. MySQL socket
creation failed; offline migration SQL is not live MySQL validation.

## Validation follow-up — 2026-12-11

Profile updates now validate trimmed names, email syntax/length and gender length
before mutation. Duplicate email returns 409, including a database uniqueness race;
rejected changes retain the original record. Budget create/edit rejects duplicate
user/category/month/year combinations, matching trimmed category labels without case.
Writes acquire the user row lock on databases supporting row locks. Existing duplicate
records are not deleted or merged. A database unique constraint and live MySQL
concurrency verification remain outstanding; this is API-level protection.

Executed full backend suite: **24 passed, 0 failed** (including new profile atomicity
and duplicate-budget create/edit tests). `git diff --check` passed. No frontend changes
or schema changes in this follow-up; previous frontend build evidence is unchanged.
Authenticated browser and live MySQL verification are still pending.
