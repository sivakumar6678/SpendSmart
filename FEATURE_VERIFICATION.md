> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart post-audit verification — 2026-12-11

## Evidence boundaries

Reviewed current branch `audit/stabilization`, baseline `fb8d3a9`, working changes,
route handlers, models, migration chain, frontend wiring and previous reports.
Uncommitted work includes earlier user changes; nothing was reset, committed or pushed.
This report supersedes earlier claims of end-to-end completion.

22 existing feature groups reviewed. **0 fully verified end-to-end** across browser,
API and target MySQL. 18 are implemented with varying API/code evidence; 2 are
partial, 1 blocked (live recovery), 1 untested (responsive rendering). These status
counts are mutually exclusive. All 22 still have at least one untested acceptance
condition. Repairs touched 7 groups: income, expenses, budgets, goals, profile and
notifications and logout (some frontend repairs have build/code evidence only).

22 backend tests passed, 0 failed, using isolated synthetic SQLite databases.
Frontend lint and build passed. Public homepage rendering and FAQ expansion were
observed in the browser; the browser already held a user session, which was not used
to mutate real records. No authenticated end-to-end or responsive test was completed.

## Existing feature matrix

“Implemented” is a code status, not production certification. Test names below refer
to `backend/tests/test_stabilization.py` and do not imply browser coverage.

| Feature | Status | Frontend | Backend | Database | Executed test / evidence | Remaining work |
| --- | --- | --- | --- | --- | --- | --- |
| Registration | Implemented | Login signup form | signup validation | users | authentication_and_password_change | Browser signup and boundary coverage |
| Login / expiry | Implemented | ProtectedDashboard and 401 redirect | JWT/password-version check | users | authentication_and_password_change | Real browser expired-session flow |
| Logout | Implemented | API-first sign-out, visible failure | Persistent JWT revocation | revoked_sessions | logout_revokes_only_current_session | Browser test; expired-revocation cleanup |
| Password recovery | Blocked | Recovery UI | Hashed expiring single-use code | password reset tokens | email_recovery_is_single_use_and_scoped | Live SMTP and browser redemption |
| Profile | Implemented | EditProfileSection | Upload decoding added | users + uploaded PNG | profile_upload_is_scoped_and_rejects_svg | Duplicate-email validation, production storage and browser checks |
| Dashboard | Implemented | Overview | Full-period aggregation | income/expense records | monthly_overview_includes_opening_balance_and_uses_full_period | Browser refresh and full precision boundary |
| Income CRUD | Implemented | Income / EntryDetails | Scoped CRUD; text validation repaired | incomes | transaction_crud_and_isolation; text_validation_rejects_invalid_shapes_and_preserves_record | Browser create/edit/delete, large datasets |
| Expense CRUD | Implemented | Expense / EntryDetails | Scoped CRUD; text validation repaired | transactions | transaction_crud_and_isolation | Browser create/edit/delete |
| Search / filtering | Implemented | History and AdvancedFilters | 25-row history; optional legacy pagination | union of financial tables | combined_history_search_filters_and_pagination | Legacy lists still unbounded without limit |
| Categories | Partial | Summary and fixed labels | Aggregates; no category CRUD | Labels only | monthly_overview_includes_opening_balance_and_uses_full_period | Custom category entity and subcategories are future scope |
| Payment methods | Implemented | Label fields and breakdown | Analysis route | transaction labels | decimal_totals_and_year_boundary | Browser breakdown checks |
| Budgets | Implemented | BudgetList/Form | CRUD and utilization | budgets | budget_read_only_and_notification_deduplication | Duplicate budget constraints and MySQL concurrency |
| Saving goals | Implemented | SavingGoalList/Form | CRUD and completion recalculation | saving_goals | saving_goal_and_achievement | Browser progress updates; notification refresh |
| Insights | Partial | FinancialInsights | Rule-based comparisons | Derived from ledger | decimal_totals_and_year_boundary | Not predictive/adaptive analytics; browser checks |
| Notifications | Implemented | NotificationCenter | Full unread count, read state | notifications | notifications_count_includes_older_rows | MySQL concurrency and pagination beyond 50 displayed |
| Achievements | Implemented | AchievementsList | Explicit award evaluation | achievements | saving_goal_and_achievement | Full eligibility edge-case matrix, browser checks |
| Charts / reports | Implemented | CategoryCharts / Overview + CSV summary | Period aggregates | Derived ledger | monthly_overview_includes_opening_balance_and_uses_full_period | Browser chart rendering and CSV content round-trip |
| Responsive layouts | Untested | CSS breakpoints | N/A | N/A | Build only | Desktop/mobile visual testing across authenticated pages |
| Accounts / banks | Implemented | Accounts / AccountSelect | Scoped account CRUD | accounts | accounts_transfers_and_entry_details_are_scoped | Browser multiple-bank flow; archive future scope |
| Transfers | Implemented | Accounts transfer dialog | Scoped create/edit/delete | account_transfers | account_and_transfer_corrections | Browser balance refresh, live MySQL |
| Recurring entries | Implemented | Schedules | Manual record/skip/pause | schedules/occurrences | recurring_entries_record_skip_pause_and_replay; recurring_income_validation_and_future_guard | Concurrent requests on MySQL; browser flow |
| Feature settings | Implemented | Features switches and gated routes | No server preferences | Browser localStorage | Code inspection and build | Cross-device settings missing; browser switches |

## Issues and repairs in this pass

- Financial text fields accepted arrays, whitespace-only labels and overlong values.
  Added shared validation for income, expense, budget and goal mutations. Empty date
  edits are rejected. Regression test verifies rejected edits preserve the record.
- Transaction editing converted amount strings through `parseFloat` before sending.
  Removed that conversion. Existing API responses still emit floating JSON numbers;
  full-range exact monetary round-tripping remains unresolved.
- Profile uploads trusted filename extensions. Installed/pinned Pillow 13.0.0;
  decode permitted formats, reject oversized/decompression-bomb images, re-encode
  to PNG and discard metadata. Tests now reject fake PNG content and open saved PNGs.
  Reference: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
- Shared refresh omitted budget and goal lists. Included both in mutation refresh.
- Notification read failures were only logged. Added a visible shared error.

## Technical verification and unresolved findings

API URLs are centralized with one localhost development fallback. Allowlisted CORS,
JWT ownership, password-change invalidation, no default debug, Decimal validation,
read-only budget/achievement GETs, month boundaries and sequential deduplication have
code/API evidence. Production safety is **not established**: localStorage bearer
credentials, per-process rate limiting, live SMTP, public
upload storage, incomplete profile field validation, missing budget uniqueness,
unbounded legacy lists, duplicated context/form fetches and floating JSON monetary
boundaries remain. MySQL migrations/concurrency have not run against a live service.
Migration `d4302e19b523` adds revoked_sessions; local SQLite backed up and upgraded, isolated round-trip tests executed, MySQL SQL generated. Downgrading removes revocations and may re-enable still-valid tokens; do not downgrade with active sessions.

## Future capability matrix

For missing rows, frontend/backend/database/runtime are all absent, no fixes were
applied, and the remaining work is the roadmap design and implementation.

| Capability | Status | Frontend / backend / database evidence | Runtime evidence / remaining work |
| --- | --- | --- | --- |
| Multiple wallets/accounts | Implemented | Accounts + scoped APIs + accounts table | API suite; browser pending |
| Wallet transfers | Implemented | Dialog + transfer API + transfer table | API suite; browser pending |
| Recurring income/expenses | Implemented | Schedules + manual processing + unique occurrences | API suite; concurrent MySQL pending |
| Subscription tracking | Partial | Can model a subscription as recurring expense | No dedicated subscription lifecycle |
| Custom categories/subcategories | Partial | Free-form API labels, fixed UI categories; no category entities | CRUD/taxonomy missing |
| CSV/Excel import | Missing | No import module | Design preview/mapping/deduplication |
| CSV/Excel/PDF export | Partial | Monthly CSV summaries only | Detailed CSV, Excel and PDF missing |
| Advanced analytics | Partial | Category/payment/month comparisons | No advanced analytical models |
| Smart categorization | Missing | No rules engine | Future explicit opt-in rules |
| Adaptive budgeting | Missing | Fixed user-entered budgets only | Future scope |
| Spending predictions | Missing | No prediction engine | Future scope |
| Safe-to-spend | Missing | Available balance is not safe-to-spend | Define obligations and forecast semantics |
| Affordability simulator | Missing | No simulator | Depends on reliable cash-flow model |
| Financial health score | Missing | No score model | Define transparent non-advisory methodology |
| Behavioral spending analysis | Missing | Basic summaries only | Define evidence-based metrics |
| Emotional spending tracking | Missing | No fields/UI | Optional consent and deletion design |
| Weekly/monthly summaries | Partial | Monthly reports; no weekly digest | Weekly periods/delivery missing |
| Shared wallets/splitting | Missing | Single-user ownership | Permission model and settlement ledger |
| Offline-first PWA | Missing | No offline queue/service worker | Conflict resolution and secure storage |
| Backup/restore | Partial | Manual local SQLite backups only | No user-facing validated restore flow |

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
