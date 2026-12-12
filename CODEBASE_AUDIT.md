> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart codebase audit

## Baseline

The source was inspected in the existing local checkout and compared with the writable EMS copy. Commit `fb8d3a9` was the Git baseline. The original checkout already had 87 status entries, including staged edits and generated files. The EMS copy was attached to the existing history on `audit/stabilization`. Review the branch diff before committing, since it includes work that predates this audit.

| Severity | Finding | Affected areas | Fix and status |
| --- | --- | --- | --- |
| Critical | The original checkout accepted a password reset with just an email and new password. | `backend/routes.py`, login view | Fixed in the EMS branch. Current-password change or possession of a short-lived, single-use emailed code is required. |
| High | Signing configuration was unchecked, JWTs stayed valid after a password change, direct Flask execution enabled debug, and CORS accepted all origins. | `backend/app.py`, `backend/config.py`, `backend/routes.py` | Signing key required, password changes revoke existing tokens, debug disabled by default, and API CORS uses an allowlist. |
| High | Browser bearer tokens persist in local storage and sign-out only clears browser state. | Login view, logout view, API service | Shortened token lifetime and added invalid-session redirects. Browser-readable storage and server-side logout revocation remain open. |
| High | Money was stored as binary floats. Invalid input and malformed bodies could cause 500 responses. | Models, routes, migration chain | MySQL decimal migration and shared amount validators added. SQLite test upgrade and downgrade verified. Live MySQL migration remains unverified. |
| High | Legacy Windows setup text and original documentation contained a password, and source installation instructions had drifted. | README, local setup scripts, environment config | Removed credential from the EMS copies and documented environment configuration. Previously exposed credentials still need rotation by their owner. |
| High | Password endpoints lacked throttling and error handlers exposed exceptions. | Flask setup and routes | Added bounded per-process throttles and generic database errors. A shared production rate limit remains necessary for multiple workers. |
| Medium | Profile uploads could fail when the folder was missing, reuse filenames, and accept active file types. | Profile route, static file handling | Random filenames, dedicated image-extension allowlist, upload size limit, and no-sniff header. Content decoding and private storage remain open. |
| Medium | Dashboard fetched the same initial data twice, while mutation refreshes left some totals stale. | Dashboard, context, retired dashboard hook | Consolidated initial fetch and refreshes. Some form-specific lists still fetch locally. |
| Medium | Edit, delete and advanced filtering existed as API routes or unused components but were unreachable from the income and expense tables. | Financial views and transaction components | Connected the existing components and controls. Browser interaction remains unverified. |
| Medium | Budget analysis and achievement GETs wrote records. Repeated reads duplicated notifications, and unread count used only the latest 50. | Routes and context | GETs now read only. Explicit POST refreshes handle results and use scoped duplicate checks. Unread count is calculated across the account. Concurrency was not tested against MySQL. |
| Medium | Saving goals could remain complete after falling below target. Achievement month and streak windows were inaccurate. | Goal and achievement routes | Completion is recalculated on writes. Monthly achievements evaluate the last closed month and streaks use the seven calendar dates through today. |
| Medium | Month predicates repeated date extraction, some chart totals came from limited results, and filter lists could grow without bounds. | Financial routes, dashboard and category views | Replaced month extraction with half-open ranges, use server balance, and added opt-in filter pagination. Period-wide category charts and paginated UI remain open. |
| Medium | Source tree tracked generated Python bytecode and lacked automated regression coverage. | Git index, backend tests, frontend lint | Bytecode removed from the index. Added isolated backend tests and repaired frontend lint findings. |
| Medium | Workstation startup, MySQL connectivity, real SMTP, and deployment were not verified. | Runtime and service configuration | Flask application and builds verified in-process. Socket binding and live service checks remain open. |

## Feature verification

| Feature | Status and evidence |
| --- | --- |
| Registration, login, password change | API tests passed. Invalid and revoked sessions are rejected. |
| Logout | Existing client behavior retained. Browser verification and server-side revocation remain open. |
| Password recovery | API issuance and redemption passed with mocked SMTP. Live delivery requires configuration and verification. |
| Profile | Profile data API and local upload API tested. Browser display and production storage remain open. |
| Dashboard, categories, charts and reports | Dashboard and chart components compile. API balance and month boundaries tested. Category summaries depend on the data currently supplied to the chart. No complete standalone reports workflow was found. |
| Income, expenses, editing, deletion, filtering | API CRUD, user isolation, filters and optional pagination tested. Existing React controls now connected. |
| Budgets and saving goals | Tested threshold math, alerts, validation, and goal state changes on isolated SQLite. |
| Insights and payment-method analysis | Tested prior-month comparison and payment label aggregates. |
| Notifications and achievements | Tested total unread count, read-all, read-only GETs, and sequential deduplication. Production concurrency remains open. |

## Recurring entries follow-up

| Finding | Files | Severity | Resolution/status |
| --- | --- | --- | --- |
| No recurring-entry workflow | `backend/schedules.py`, `workspace/Schedules.jsx` | Enhancement | Implemented manual approval, skip and pause/resume |
| Repeated posting could duplicate financial records | `models.py`, `schedules.py`, migration `c3201d98a412` | High | Unique occurrence constraint and atomic compare-and-set; sequential replay tested, live MySQL concurrency pending |
| Month-end recurrence could drift | `schedules.py` | Medium | Original day retained; month-end and leap-year tests passed |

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
