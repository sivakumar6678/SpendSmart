> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart product development

## Research sources

- [YNAB features](https://www.ynab.com/features) covers goals, spending reports and net worth reporting.
- [Actual Budget](https://actualbudget.org/) covers account tracking and financial file imports.
- [Actual scheduled transactions](https://master.www.actualbudget.org/docs/tour/schedules/) describes automatic entry or manual approval of scheduled transactions.

These are capability references. Competitive superiority and production readiness have not been established.

## Delivered in this increment

Workspace settings allow category, budget, goal, report, insight and achievement pages to be hidden and restored. Preferences belong to the current browser. Hidden routes lead to settings, existing records are retained, and disabled planning modules stop their initial and refresh requests. Budgets, goals, insights and achievements load separate JavaScript chunks on demand.

Accounts support corrections to names, types and opening balances. Transfers support corrections to their source, destination, amount and date. Account ownership is checked before each edit. Account balances are derived again from transaction and transfer records after an edit.

## Further work

| Priority | Capability | Acceptance criteria |
| --- | --- | --- |
| Delivered | Recurring bills and transactions | Due list, explicit record/skip approval, pause/resume, duplicate protection, month-end and leap-year tests |
| 2 | CSV import | Field mapping, preview, row errors, duplicate detection, safe retry, account ownership |
| 3 | Detailed exports | Complete filtered income, expenses and transfers with exact monetary values |
| 4 | Account archiving | Preserve history and prevent selection for new entries while archived |
| 5 | Production verification | Live MySQL migrations and concurrency, browser workflows, recovery email, revocable sessions, shared rate limiting |
| 6 | Personalization sync | Per-user saved settings across browsers and devices |

Optional-page switches control workspace visibility and fetching. They do not uninstall server modules or delete financial data. A complete physical uninstall mechanism is outside the current implementation.
