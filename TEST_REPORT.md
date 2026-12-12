> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart verification report

Verified on Linux with Node.js 24.22.2, npm 11.19.1, Python 3.12.3 and MySQL Client 8.0.46.

| Check | Result | Command or evidence |
| --- | --- | --- |
| Backend API and schema suite | 20 passed, 0 failed | From `backend`, `venv/bin/python -m unittest discover -s tests -v` |
| Frontend lint | Passed with 0 errors and 0 warnings | From `frontend`, `npm run lint` |
| Frontend production build | Passed | From `frontend`, `npm run build` |
| Python package compatibility | Passed for the local environment | From `backend`, `venv/bin/python -m pip check` |
| Frontend lockfile consistency | Offline dry run passed | From `frontend`, `npm ci --dry-run --offline --ignore-scripts --no-audit --no-fund` |
| MySQL migration SQL | Generated through the new revision | With an isolated MySQL URL in the environment, `venv/bin/python -m flask --app app db upgrade --sql` |
| SQLite migration | Upgrade and downgrade passed with a retained synthetic amount | Verified by the backend suite |
| Startup commands | Shell syntax passed. Local HTTP startup smoke test passed. | `bash -n setup.sh start.sh` and `./start.sh` |
| MySQL connectivity and migration | Blocked | The normal MySQL socket was unavailable and a separate temporary server attempt never produced a connectable socket. Generated SQL was not executed on MySQL. |
| Browser frontend/backend integration | Unverified | Local HTTP listeners now work; browser interaction has not been exercised. |
| Live SMTP | Unverified | Recovery issuance and redemption were tested with mocked delivery. |
| Current dependency advisories | Unverified | Package checks ran locally. Offline npm audit cannot establish the current advisory state. |

The backend suite uses temporary SQLite files and synthetic accounts. Cases cover account registration, login, password changes, recovery and replay rejection, rate limiting, cross-user CRUD isolation, decimal totals, the December–January boundary, budget utilization, goal completion, notification deduplication and counts, achievements, CORS, malformed inputs, profile uploads, filter pagination and migrations.

The local verification reused project packages due to restricted dependency network access. Before release, install into fresh environments with registry access, run MySQL migration and concurrency checks on synthetic data, and verify transaction and authentication screens in a browser.

## Workspace redesign checks

The redesigned workspace adds two API regression tests covering month and
year rollovers, complete period breakdowns, account balances, transfer
isolation, and read-only details. The suite contains 16 passing tests.
Frontend lint and production build passed. The local development SQLite
database was backed up and upgraded to `b2108c477d12`. MySQL migration SQL
was generated, while live MySQL and browser interaction remain unverified.

## Recurring entries verification — 2026-12-11

Latest backend suite: **20 passed, 0 failed**. Frontend lint and production build
passed. The recurring page is a separate lazy-loaded chunk. Tests cover expense and
income posting, exact stored amounts, invalid values, future-date rejection,
cross-user access, replay deduplication, skipping, pause/resume and calendar boundaries.
The existing migration round-trip test also ran with the new migration.

The local SQLite database was backed up before upgrading to `c3201d98a412`.
MySQL SQL generation through this revision passed; live MySQL migrations and concurrent
request behavior remain unverified. No browser-level interaction test was run.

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
