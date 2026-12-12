> Current audit (2026-12-12): [development handover](docs/DEVELOPMENT_HANDOVER.md), [verified progress](docs/PROGRESS.md), [test evidence](docs/TEST_REPORT.md). Older status statements below are historical and do not certify current completion.

---

# SpendSmart

SpendSmart is a simple yet effective expense tracker application designed to help users manage their income and expenses efficiently. This project is developed as a mini-project for a college internship review, with plans for future enhancements and deployment.

---

## Features

- **User Profile**: Displays user details, including name, profile picture, email, and account balance.
- **Income and Expense Tracking**: Add, filter, and view recent income and expense transactions.
- **Dashboard**: Provides an overview of income and expenses in a full-page format.
- **Sidebar Navigation**: Easy access to sections like Profile, Dashboard, Income, Expenses, Logout, and Categories.
- **Workspace settings**: Hide or restore optional modules without deleting data.
- **Recurring entries**: Weekly, monthly and yearly income or expenses, with manual record/skip approval and pause/resume.

---

## Project Structure

The repository is divided into the following sections:

- **Frontend**: Developed using React.js for a dynamic and user-friendly interface.
- **Backend**: Powered by Flask-SQLAlchemy with MySQL for database integration.
- **Virtual Environment**: Created in `backend/.venv`.

## Local setup

Install Python 3.12 and Node.js. From the project root, run:

```bash
./setup.sh
```

Create configuration files from the examples. Keep any existing local configuration
and use a separate database for testing.

```bash
cp -n backend/.env.example backend/.env
cp -n frontend/.env.example frontend/.env
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Set `SQLALCHEMY_DATABASE_URI` to a MySQL URL using a dedicated account.
URL-encode special characters in credentials. Put the generated secret in
`JWT_SECRET_KEY`. Keep local credentials out of source control.
For local testing without MySQL, set
`SQLALCHEMY_DATABASE_URI=sqlite:///spendsmart-local.sqlite3`.

Use `CORS_ORIGINS` for a comma-separated list of trusted browser origins.
Optional email recovery requires a STARTTLS SMTP relay configured through
`SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, and, when required by the relay,
`SMTP_USERNAME` and `SMTP_PASSWORD`.

Apply migrations and start the app:

```bash
(cd backend && .venv/bin/python -m flask --app app db upgrade)
./start.sh
```

Open [http://localhost:5173](http://localhost:5173). For a frontend that
connects to a different API, set `VITE_API_URL` to the API base URL,
including its `/api` path.

## Checks

```bash
(cd backend && .venv/bin/python -m unittest discover -s tests -v)
(cd frontend && npm run lint && npm run build)
```

Use the [architecture notes](ARCHITECTURE.md) before applying the decimal migration to an
existing MySQL database. See the [audit report](CODEBASE_AUDIT.md) for open release checks.

## Project Screenshots

- Signup Screen
![Signup Screen](images/image.png)
- Dashboard View
![Dashboard](images/dashboard.png)

---

## Future Enhancements

- Deployment on a cloud platform.
- Advanced analytics and reporting tools.
- Enhanced security features.

---

## Technologies Used

### Frontend:

- React.js
- Material UI
- CSS

### Backend:

- Flask
- Flask-SQLAlchemy
- MySQL

---

## Contribution Guidelines

Contributions are welcome! Follow these steps to contribute:

1. Fork the repository.
2. Create a new branch:
  ```bash
  git checkout -b feature-name
  ```
3. Commit your changes:
  ```bash
  git commit -m "Add feature"
  ```
4. Push to the branch:
  ```bash
  git push origin feature-name
  ```
5. Open a pull request.

---

## Contact

Developed by Chandragari Sivakumar.  
Feel free to reach out at chandragarisivakumar@gmail.com for queries or feedback.


## Workspace features

The overview and reports accept a month and year. Total income includes the
net activity before the selected month plus income received during the month.
Expenses for the selected month are deducted to calculate its net balance.
Monthly CSV exports contain summary totals and spending breakdowns.

Accounts track cash, bank balances, wallets and savings. Link existing entries
from their transaction details to include them in an account balance.
Unassigned entries still count in monthly totals. Account transfers affect
both accounts without creating income or expense. Available balance excludes
savings accounts, and full balance includes them. Account opening balances
and transaction history are separate inputs, so enter opening balances that
do not already include transactions you plan to assign.

After updating, run `.venv/bin/python -m flask --app app db upgrade` from
`backend` before starting the app. Revision `b2108c477d12` adds account tables
and optional account links. Existing income and expenses start unassigned.

## Recurring entries

Open **Planning → Recurring entries** to add a schedule. Recording a due occurrence
creates one normal income or expense on its due date; skipping advances the schedule
without changing balances. Repeated requests do not create duplicate transactions.
Month-end schedules preserve the original day where possible (January 31 → February
28/29 → March 31). Due status uses the backend server date. Paused schedules retain
their next unprocessed occurrence. Past occurrences are processed individually.

Hide this optional page in Workspace settings. This preserves schedules and history.
Entries require manual approval; there is no background scheduler or payment processing.
Apply migration `c3201d98a412` before using the page. Downgrading this migration drops
schedule definitions and occurrence history, so back up before a downgrade.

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

After pulling these changes, update the isolated backend environment and schema:

```bash
cd backend
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app app db upgrade
cd ..
./start.sh
```
