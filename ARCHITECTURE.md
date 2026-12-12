> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart architecture

| Layer | Implementation |
| --- | --- |
| Browser | React, React Router, Material UI and Chart.js. The dashboard is loaded on demand and shares its state through context. |
| API client | Vite reads `VITE_API_URL`. The service supplies authorization headers and handles invalid sessions. Existing form calls reference the same API base. |
| API | Flask mounts the SpendSmart blueprint under `/api`. CRUD and filtered reads verify JWTs and scope records to the authenticated user. |
| Authentication | Flask-Bcrypt verifies passwords. JWTs last one hour and are invalid after a password change. Optional email recovery uses existing token storage, hashed codes and STARTTLS SMTP. |
| Storage | MySQL is the target database. SQLAlchemy models and Flask-Migrate handle schema changes. The automated suite uses isolated SQLite databases. |
| Money | Validation and service calculations use Decimal. MySQL uses `DECIMAL(18,2)`. Amounts cross the API as exact two-decimal strings; frontend Number conversions remain an open precision defect. SQLite has different numeric semantics and is for local verification only. |
| Derived features | Read-only GET endpoints serve budget and achievement data. Explicit POST refreshes can create events. On MySQL they take an account row lock during deduplication. |
| Uploads | Flask stores image files under its local static directory. A multi-instance deployment needs a persistent shared volume or compatible storage, plus an access-control decision for profile images. |

## Schema lifecycle

The current migration chain ends at `d6e7f8a9b0c1`; see docs/BASELINE_AUDIT.md for forward repair and duplicate-preservation behavior. It converts monetary columns to fixed scale without creating or dropping user records. Upgrading an existing database rounds legacy values to the database's two-decimal behavior. Downgrading restores the prior column type but cannot recover precision already lost to a scale conversion. On MySQL, DDL transactions and locking differ from SQLite. Back up, assess legacy values and verify the migration on a restored test copy before using it on a live database.

The transaction and income filter endpoints accept optional `limit` from 1 to 100 and a nonnegative `offset`. Existing calls without pagination parameters retain their response behavior.

## Production validation still needed

Use an HTTPS reverse proxy and a production WSGI runner. Configure shared auth throttling in a multi-worker deployment, rotate previously exposed credentials, and verify storage permissions and backups. The current frontend uses browser-readable bearer tokens and requires a separate session migration before a public production launch.

## Recurring entries

`schedules.py` owns schedule listing, creation, pause/resume and occurrence processing. `Schedule` holds the original calendar anchor and next due date. `ScheduleOccurrence` uniquely identifies each processed schedule/date pair. A record operation atomically advances the schedule and creates a standard income/expense; skip advances without a ledger write. GET requests are read-only. The optional React page loads on demand and uses the existing authentication/API service. Due dates use the server calendar.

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
