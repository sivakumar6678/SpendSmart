# SpendSmart — Personal Finance, Budgeting and Savings

> **Your finances, intelligently organized.** SpendSmart is a privacy-first personal finance manager that helps you understand, track, and improve your financial health through data-driven insights.

---

## ✨ Key Features

- **Complete Financial Tracking** — Record income, expenses, budgets, and savings goals in one unified platform
- **Intelligent Insights** — AI-powered financial health scores, spending patterns, and recommendations
- **Robust Budgeting** — Create monthly budgets with rollover capability and custom scheduling
- **Savings Goals** — Set and track progress toward specific financial targets
- **Advanced Categories** — Built-in taxonomy with custom subcategories and tags
- **Secure PIN Protection** — Optional server-verified PIN for sensitive financial data
- **Offline-First PWA** — Works offline with automatic sync when reconnected
- **Privacy Focused** — Your financial data stays private and local

---

## 🏗️ Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   React Frontend │────▶│  Flask Backend  │────▶│ MySQL Database  │
│  (Material UI)   │     │   (SQLAlchemy)  │     │   (Exact $)    │
└─────────────────┘     └─────────────────┘     └─────────────────┘
       │                        │                        │
       ▼                        ▼                        ▼
   Service Worker          JWT Authentication      Precision DECIMAL
   (Offline/Online)        CSRF Protection         Financial Records
```

### Technology Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | React 18, Vite, Material UI, Chart.js, Workbox |
| **Backend** | Flask, SQLAlchemy, Flask-JWT-Extended, Flask-Bcrypt |
| **Database** | MySQL (production), SQLite (local) |
| **Money** | Python Decimal for exact precision |

---

## 🚀 Quick Start

### Prerequisites
- Python 3.12+
- Node.js 18+
- MySQL 8.0+ (or SQLite for local development)

### Setup

```bash
# Clone and enter
cd SpendSmart

# Run the setup script (installs dependencies)
./setup.sh

# Configure environment
cp -n backend/.env.example backend/.env
cp -n frontend/.env.example frontend/.env

# Generate a secure JWT secret
python3 -c "import secrets; print(secrets.token_hex(32))"
# Add the output to backend/.env as JWT_SECRET_KEY

# Use SQLite for local testing (add to backend/.env):
# SQLALCHEMY_DATABASE_URI=sqlite:///spendsmart-local.sqlite3

# Apply database migrations
(cd backend && .venv/bin/python -m flask --app app db upgrade)

# Start development servers
./start.sh
```

### Card payments and upgrades

The Accounts update requires migration `l9a0b1c2d3e4`. Use the database upgrade command above after verifying the target database and backup. This adds nullable links to the card, statement date and payment. Existing records are preserved. Downgrade stops if it would discard payment links.

Use **Accounts → Cards & Pay Later → Plan bill** for one active reminder per card. After paying the lender, use **Planned expenses → Record payment** once. This records the settlement in SpendSmart. It does not send a payment to a bank. A partial payment leaves the unpaid statement balance on the calendar. Use **Edit** to link an older Accounts reminder or review a changed bill before recording it. Previously confirmed purchases are unchanged.

### Access

Open your browser and navigate to **[http://localhost:5173](http://localhost:5173)**

---

## 📖 Documentation

Comprehensive documentation available in the repository:

- **[DOCS.md](DOCS.md)** — Complete technical documentation with API reference, architecture, and deployment guide
- **[README.md](README.md)** — This file (project overview and quick start)
- **[ARCHITECTURE.md](ARCHITECTURE.md)** — System architecture decisions and data flow
- **[docs/DEVELOPMENT_HANDOVER.md](docs/DEVELOPMENT_HANDOVER.md)** — Development handover notes
- **docs/spendsmart-v2/modules/** — Module requirements (M1-M8, P1-P9, A1-A7, I1-I8, E1-E8)
- **[docs/spendsmart-v2/CURRENT_CHECKPOINT.md](docs/spendsmart-v2/CURRENT_CHECKPOINT.md)** — Current implementation status
- **[docs/spendsmart-v2/OPEN_DECISIONS.md](docs/spendsmart-v2/OPEN_DECISIONS.md)** — Open product decisions
- **[docs/spendsmart-v2/DEVELOPMENT_PLAN.md](docs/spendsmart-v2/DEVELOPMENT_PLAN.md)** — Execution roadmap

---

## 💻 Development Guide

### Project Structure

```
SpendSmart/
├── backend/                 # Python/Flask backend
│   ├── app.py              # Application factory
│   ├── routes.py           # API endpoints
│   ├── models.py           # Database models
│   ├── config.py           # Configuration
│   └── tests/              # Backend tests
├── frontend/                # React frontend
│   ├── src/
│   │   ├── App.jsx         # Main entry
│   │   ├── services/api.js # API client
│   │   └── Dashboard Component/  # UI components
│   └── public/             # Static assets
├── docs/                    # Documentation
└── images/                  # Screenshots, logos
```

### Running Tests

```bash
# Backend tests
(cd backend && .venv/bin/python -m unittest discover -s tests -v)

# Frontend lint and build
(cd frontend && npm run lint && npm run build)
```

---

## 🔒 Security Features

- **PIN Protection** — Optional 6–12 digit PIN with server verification and a five-minute idle lock
- **JWT Authentication** — Secure session management with HttpOnly cookies
- **Password Security** — Bcrypt hashing with bcrypt rounds
- **Session Revocation** — Immediate invalidation on password change
- **CSRF Protection** — Token-based protection for state-changing requests
- **Rate Limiting** — Throttled authentication attempts

---

## ☁️ Production Deployment

### Build the Frontend

```bash
cd frontend
VITE_API_URL=/api npm run build
```

### Environment Variables

```bash
# Required in production
SQLALCHEMY_DATABASE_URI=<mysql-connection-string>
JWT_SECRET_KEY=<strong-random-key>
SPENDSMART_ENV=production
JWT_COOKIE_SECURE=true
SERVE_SPA=true
CORS_ORIGINS=https://yourdomain.com
```

### Deployment

```bash
# Install dependencies
cd backend
.venv/bin/pip install -r requirements.txt

# Start Gunicorn (behind nginx reverse proxy)
.venv/bin/gunicorn -c gunicorn.conf.py wsgi:app

# Health check
curl -f http://localhost:8000/health
```

---

## 🤝 Contributing

We welcome contributions! Please follow these steps:

1. Fork the repository
2. Create a feature branch: `git checkout -b feature-name`
3. Make your changes
4. Run tests to ensure everything works
5. Commit your changes: `git commit -m "Add feature"`
6. Push to the branch: `git push origin feature-name`
7. Open a Pull Request

---

## 📄 License

This project is developed as an educational portfolio project. All rights reserved.

---

## 📞 Contact

Developed by **Chandragari Sivakumar**<br>
Email: chandragarisivakumar@gmail.com

For bugs, feature requests, or contributions, please open an issue or pull request.

---

## 🙏 Acknowledgments

SpendSmart is a comprehensive personal finance solution built with modern web technologies, designed to help users take control of their financial lives with confidence and clarity.