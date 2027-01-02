# SpendSmart Documentation

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Technology Stack](#technology-stack)
4. [Backend API Documentation](#backend-api-documentation)
5. [Frontend Components](#frontend-components)
6. [Database Schema](#database-schema)
7. [Authentication & Security](#authentication--security)
8. [Development Guide](#development-guide)
9. [Production Deployment](#production-deployment)

---

## Overview

SpendSmart is a comprehensive personal finance management application that enables users to track income, expenses, budgets, savings goals, and financial insights. The application provides a secure, privacy-focused environment for managing personal finances with PIN-based browser protection for sensitive data.

**Key Features:**
- Income and expense tracking with categorization
- Budget planning with rollover capability
- Savings goals and emergency fund calculator
- Financial insights and analytics
- Recurring transactions
- Credit card and loan management
- PIN-based browser security

---

## Architecture

### System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Front-End (React)                         │
├─────────────────────────────────────────────────────────────────┤
│  BrowserRouter → Routes → Components → API Service (axios)      │
│  Context API for state management                                │
│  Material UI for components                                     │
└────────────────────────┬────────────────────────────────────────┘
                         │ REST API (HTTPS)
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                         Back-End (Flask)                         │
├─────────────────────────────────────────────────────────────────┤
│  Flask App → Blueprints → SQLAlchemy → MySQL                    │
│  JWT Authentication                                               │
│  Decimal for monetary precision                                 │
└────────────────────────┬────────────────────────────────────────┘
                         │ SQL
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                           MySQL Database                         │
├─────────────────────────────────────────────────────────────────┤
│  Users, Transactions, Income, Budgets, Goals, Accounts          │
│  Saving Pockets, Loans, Credit Cards, Tags                      │
│  Scheduled Entries, Notifications                               │
└─────────────────────────────────────────────────────────────────┘
```

### Layer Breakdown

| Layer | Technology | Description |
|-------|------------|-------------|
| **Browser** | React 18, React Router, Material UI | SPA with dynamic imports |
| **State** | React Context API | Shared state management |
| **API Client** | Vite + Axios wrapper | JWT/auth handling, CSRF protection |
| **API** | Flask + Blueprints | REST endpoints with JWT validation |
| **ORM** | SQLAlchemy + Flask-Migrate | Database abstraction and migrations |
| **Database** | MySQL (production) / SQLite (local) | Financial data storage |
| **Money** | Python Decimal | Exact monetary calculations |

---

## Technology Stack

### Frontend

- **React 18** - Component-based UI framework
- **React Router v6** - Client-side routing
- **Material UI (MUI)** - Component library with theming
- **Vite** - Build tool and dev server
- **Axios** - HTTP client for API requests
- **Chart.js** - Data visualization
- **Workbox** - PWA service worker

### Backend

- **Flask** - WSGI web framework
- **Flask-JWT-Extended** - JWT authentication
- **Flask-Bcrypt** - Password hashing
- **Flask-SQLAlchemy** - ORM
- **Flask-Migrate** - Database migrations
- **Pillow** - Image processing
- **MySQL Connector** - Database driver

### DevOps

- **Gunicorn** - WSGI HTTP server
- **nginx** - Reverse proxy (recommended)
- **Node.js** - Frontend build tooling

---

## Backend API Documentation

### Authentication Endpoints

#### POST /api/login
Authenticate user and establish session.

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "string"
}
```

**Response:**
```json
{
  "message": "Login successful"
}
```

#### POST /api/signup
Create a new user account.

**Request Body:**
```json
{
  "username": "string",
  "fullName": "string",
  "email": "user@example.com",
  "password": "string"
}
```

#### POST /api/logout
Invalidate current session.

#### POST /api/password-recovery
Request password reset code.

#### POST /api/reset-password
Reset password using recovery code or current password.

### Transaction Endpoints

#### POST /api/add-income
Add new income entry.

**Request Body:**
```json
{
  "source": "Salary",
  "amount": 50000.00,
  "date": "2024-01-15",
  "accountId": 1,
  "paymentMethod": "Bank Transfer",
  "notes": "Optional notes",
  "tags": ["salary", "primary"]
}
```

#### POST /api/add-expense
Add new expense entry.

**Request Body:**
```json
{
  "category": "Food",
  "amount": 500.00,
  "date": "2024-01-15",
  "accountId": 1,
  "paymentMethod": "Credit Card",
  "notes": "Restaurant dinner",
  "tags": ["dining", "weekend"]
}
```

### Budget Endpoints

#### GET /api/budgets
Retrieve all budgets with optional filters.

#### POST /api/budgets
Create new budget entry.

**Request Body:**
```json
{
  "category": "Food",
  "amount": 15000.00,
  "periodKind": "monthly",
  "month": 1,
  "year": 2024
}
```

#### POST /api/budgets/{id}/rollover
Carry unused budget to next period.

### Savings Goals

#### GET /api/saving-goals
Retrieve all savings goals.

#### POST /api/saving-goals
Create new savings goal.

**Request Body:**
```json
{
  "title": "Emergency Fund",
  "targetAmount": 500000.00,
  "targetDate": "2024-12-31",
  "priority": 1,
  "accountId": 2,
  "kind": "emergency_fund"
}
```

### Analytics

#### GET /api/budget-analysis
Get monthly budget analysis with actual spending.

#### GET /api/financial-insights
Get AI-powered financial insights and recommendations.

#### GET /api/emergency-fund/coverage
Calculate emergency fund coverage.

### PIN Security

#### POST /api/pin/unlock
Unlock with balance PIN.

#### GET /api/pin/status
Check PIN protection status.

---

## Frontend Components

### Dashboard Layout
```
src/
├── App.jsx                    # Main router and layout
├── Brand.jsx                  # Logo component
├── services/
│   └── api.js                 # API service with JWT handling
└── Dashboard Component/
    ├── index.jsx              # Main dashboard
    ├── workspace/
    │   ├── Overview.jsx       # Financial overview
    │   ├── Income.jsx         # Income tracking
    │   ├── Expense/index.jsx  # Expense tracking
    │   ├── Accounts.jsx       # Account management
    │   ├── BudgetList.jsx     # Budgets
    │   ├── SavingGoalList.jsx # Savings goals
    │   ├── History.jsx        # Transaction history
    │   ├── Analytics.jsx      # Insights view
    │   ├── Schedules.jsx      # Recurring transactions
    │   └── PinGate.jsx        # PIN lock screen
    └── components/
        └── common/
            └── LoadingIndicator.jsx
```

### Key Features

1. **Workspace Switching** - Tabs for different financial views
2. **Offline Queue** - Queued entries sync when online
3. **PWA Support** - Installable with offline caching
4. **Responsive Design** - Mobile-first approach

---

## Database Schema

### Core Tables

#### User
- `id` (PK, UUID)
- `username` (unique)
- `email` (unique)
- `password_hash`
- `full_name`
- `gender`
- `profile_pic`

#### Transaction (Expenses)
- `id` (PK)
- `user_id` (FK)
- `account_id` (FK, nullable)
- `category`
- `subcategory_id` (FK)
- `amount` (DECIMAL)
- `date`
- `payment_method`
- `notes`
- `refund_of` (FK to self)

#### Income
- `id` (PK)
- `user_id` (FK)
- `account_id` (FK, nullable)
- `source`
- `subcategory_id` (FK)
- `amount` (DECIMAL)
- `date`
- `payment_method`

#### Budget
- `id` (PK)
- `user_id` (FK)
- `category`
- `subcategory_id` (FK)
- `account_id` (FK, nullable)
- `period_kind` (monthly/weekly/daily/custom)
- `amount` (DECIMAL)
- `month`, `year`
- `event_label` (for custom events)

#### SavingGoal
- `id` (PK)
- `user_id` (FK)
- `title`
- `target_amount` (DECIMAL)
- `current_amount` (DECIMAL)
- `target_date`
- `priority` (1-5)
- `account_id` (FK)
- `pocket_id` (FK)
- `kind` (goal/emergency_fund)

#### Account
- `id` (PK)
- `user_id` (FK)
- `name`
- `kind` (cash/bank/wallet/savings)
- `balance` (DECIMAL)

#### SavingsPocket
- `id` (PK)
- `user_id` (FK)
- `account_id` (FK)
- `name`
- `reserved_amount` (DECIMAL)

---

## Authentication & Security

### JWT Flow
1. User submits credentials to `/api/login`
2. Server validates and returns JWT in HttpOnly cookie
3. Frontend makes API requests with credentials
4. JWT expires after 1 hour
5. Password change invalidates all tokens

### PIN Protection
- Optional browser-level PIN for sensitive pages
- Browser lock lasts 5 minutes without activity
- Progressive delay after failed attempts
- Reset via email recovery

### Security Features
- Password hashing with bcrypt
- JWT token revocation via blocklist
- CSRF protection
- Rate limiting on authentication
- Input validation and sanitization
- File upload restrictions (image types only)

---

## Development Guide

### Prerequisites
- Python 3.12+
- Node.js 18+
- MySQL 8.0+ (or SQLite for local)

### Setup

```bash
# Clone and enter directory
cd SpendSmart

# Run setup script
./setup.sh

# Copy environment files
cp -n backend/.env.example backend/.env
cp -n frontend/.env.example frontend/.env

# Generate JWT secret
python3 -c "import secrets; print(secrets.token_hex(32))"
# Add to backend/.env as JWT_SECRET_KEY

# Create SQLite database for local testing
echo "SQLALCHEMY_DATABASE_URI=sqlite:///spendsmart-local.sqlite3" >> backend/.env

# Apply database migrations
(cd backend && .venv/bin/python -m flask --app app db upgrade)

# Start development servers
./start.sh
```

### Project Structure

```
backend/
├── app.py              # Flask application factory
├── routes.py           # API routes
├── accounts.py         # Account operations
├── transactions.py     # Transaction handling
├── budgets.py          # Budget logic
├── savings.py          # Goals and pockets
├── analytics.py        # Analytics services
├── models.py           # SQLAlchemy models
├── config.py           # Configuration
└── tests/              # Unit and integration tests

frontend/
├── src/
│   ├── App.jsx         # App entry point
│   ├── services/api.js # API client
│   └── Dashboard Component/  # Main UI
└── public/             # Static assets
```

### Running Tests

```bash
# Backend tests
(cd backend && .venv/bin/python -m unittest discover -s tests -v)

# Frontend tests
(cd frontend && npm run lint && node --test tests/*.test.mjs)

# Build
(cd frontend && npm run build)
```

---

## Production Deployment

### Environment Variables

```bash
# Required
SQLALCHEMY_DATABASE_URI=mysql+pymysql://user:pass@host/db
JWT_SECRET_KEY=<strong-random-key>
SPENDSMART_ENV=production
JWT_COOKIE_SECURE=true
SERVE_SPA=true
CORS_ORIGINS=https://yourdomain.com

# Optional: Email recovery
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_FROM=noreply@example.com
SMTP_USERNAME=...
SMTP_PASSWORD=...
```

### Build and Deploy

```bash
# Build frontend
cd frontend
VITE_API_URL=/api npm run build

# Start Gunicorn
cd backend
.venv/bin/pip install -r requirements.txt
.venv/bin/gunicorn -c gunicorn.conf.py wsgi:app

# Behind nginx reverse proxy
# Configure SSL, proxy_pass to Gunicorn on port 8000
```

### Health Check

```bash
# Health endpoint returns 200 when ready
curl -f http://localhost:8000/health
```

---

## Development Phases (v2 Roadmap)

### Current Status: 32.5% Complete (13/40 requirements verified)

| Phase | Feature | Verified ID | Status |
|-------|---------|-------------|--------|
| **Financial Management** | Accounts, Transactions, Categories, Tags | M1-M8 | 1/8 (M8 complete) |
| **Financial Planning** | Budgets, Savings Goals, Recurring, Emergency Fund | P1-P9 | 2/9 (P6, P7 complete) |
| **Financial Analytics** | Budget Analysis, Savings Insights | A1-A7 | 5/7 (A1-A5 complete) |
| **Financial Intelligence** | Health Score, Insights, Forecasts | I1-I8 | 5/8 (I2, I4-I6, I8 complete) |
| **Financial Ecosystem** | PWA, Offline, Backup, PIN, Imports | E1-E8 | 0/8 |

### Module Specifications

See `docs/spendsmart-v2/modules/` for detailed requirements:
- [01_FINANCIAL_MANAGEMENT.md](docs/spendsmart-v2/modules/01_FINANCIAL_MANAGEMENT.md)
- [02_FINANCIAL_PLANNING.md](docs/spendsmart-v2/modules/02_FINANCIAL_PLANNING.md)
- [03_FINANCIAL_ANALYTICS.md](docs/spendsmart-v2/modules/03_FINANCIAL_ANALYTICS.md)
- [04_FINANCIAL_INTELLIGENCE.md](docs/spendsmart-v2/modules/04_FINANCIAL_INTELLIGENCE.md)
- [05_FINANCIAL_ECOSYSTEM.md](docs/spendsmart-v2/modules/05_FINANCIAL_ECOSYSTEM.md)

### Key Verified Features (M8, P6, P7, A1-A5, I2, I4-I6, I8)

1. **Account Management** - Multiple accounts with balance tracking
2. **Transaction Recording** - Income, expenses, transfers, refunds
3. **Budgeting** - Monthly budgets with rollover capability
4. **Savings Goals** - Target-based savings tracking
5. **Analytics** - Budget analysis, spending patterns, insights
6. **Financial Intelligence** - Health score, recommendations

---

## Current Implementation Status

| Metric | Value |
|--------|-------|
| **Overall Completion** | 32.5% (13/40 verified requirements) |
| **SQLite Tests** | 50 passed |
| **MySQL Tests** | 47 passed |
| **Frontend Build** | ✅ Passed |
| **Frontend Lint** | ✅ Passed (2 warnings) |

### Next Checkpoint
**AUDIT-R5: Verification Expansion** — MySQL concurrency tests, browser automation, pending intelligence/Phase 6 tests.

> **Note:** No feature implementation is authorized until AUDIT-R5 verification gaps are closed.

---

## Execution Sequence

1. **AUDIT-R1**: Financial integrity closure ✅ Implemented
2. **AUDIT-R2**: Exact frontend money & historical analytics ✅ Implemented
3. **AUDIT-R3**: UI/UX operational gates ✅ Implemented
4. **Remaining Scope**: Categories/tags, cards/loans, history/undo
5. **Ongoing**: Analytics expansion, intelligence features, ecosystem

---

## Open Decisions

See [OPEN_DECISIONS.md](docs/spendsmart-v2/OPEN_DECISIONS.md) for unresolved product decisions.

Key recent decisions:
- **PIN Protection (Phase 6)**: Browser-level PIN lock, session tracking, 5-minute inactivity timeout
- **Offline Mode (Phase 6)**: PWA shell, IndexedDB queue for creates only, idempotency keys
- **Safety Score (Phase 5)**: Savings rate, budget adherence, debt load, emergency coverage
- **Mobile Animations**: Smooth transitions for PIN entry, form transitions, button feedback