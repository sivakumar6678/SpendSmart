> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

# SpendSmart V2 roadmap

No new modules were implemented during verification.

| Order | Work | Dependencies / exit criteria |
| --- | --- | --- |
| 0 | Finish stabilization | Live isolated MySQL, synthetic browser E2E, desktop/mobile console/network checks; all existing flows passing |
| 1 | Session and data integrity | Revocable sessions, secure cookie/CSRF design, shared throttling, exact money transport, profile validation, database constraints; migration and security tests |
| 2 | Backup and restore | Export version/schema manifest, ownership checks, restore preview and rollback; synthetic restoration drill |
| 3 | Custom categories | Owned category/subcategory models, reversible migration, existing-label mapping, CRUD and chart compatibility |
| 4 | CSV import and detailed export | Exact values, field mapping, preview, row errors, duplicate identity and safe retries; then Excel/PDF |
| 5 | Recurring/subscription refinement | Edit/archive schedules, review backlog, deterministic idempotency, subscription renewal summary |
| 6 | Weekly/monthly summaries and analytics | Unified reporting periods and exact aggregates; transparent rules for categorization |
| 7 | Cash-flow planning | Explicit obligation model before safe-to-spend, affordability simulations or predictions; avoid presenting uncertain results as guarantees |
| 8 | Optional behavioral features | Explicit opt-in, transparent metrics, emotional-data deletion and privacy controls |
| 9 | Shared wallets / splitting | Membership authorization, audit trail, settlement ledger and cross-user tests |
| 10 | Offline PWA | Stable sync contract, conflict resolution, device/session revocation and recovery tests |

Keep React/Flask/MySQL, no bank connections or payment processing, no paid services.
Use independently removable feature modules and explicit visibility flags. Current
browser switches hide pages; they do not uninstall backend code or delete records.
