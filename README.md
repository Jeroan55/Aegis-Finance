# Aegis Finance

**Unified Net Worth Intelligence Platform**

Aegis is a multi-source financial aggregation platform designed to consolidate financial accounts, investment portfolios, payment processors, and digital collectibles into a unified wealth management system.

The platform provides a centralized view of personal net worth by collecting, normalizing, and analyzing financial data from multiple sources.

![Aegis dashboard (sample data)](docs/dashboard-sample.png)

*Dashboard screenshot. All figures are made-up sample data.*

## Overview

Managing wealth across multiple financial platforms can make it difficult to maintain an accurate picture of personal finances.

Aegis addresses this problem by integrating different financial data sources into a single platform, providing consolidated asset valuation, historical net worth analysis, and financial insights.

### Supported Data Sources

| Provider | Data | Integration Method | Status |
|---|---|---|---|
| Stockbit | Stock holdings, live portfolio valuation, RDN cash | Manual holdings + automatic prices (Yahoo Finance) | ✅ Available |
| BCA, Jenius, Krom | Account balances | Manual entry | ✅ Available |
| DANA | E-wallet balance | Manual entry | ✅ Available |
| PayPal | Wallet balance (USD, converted to IDR) | Manual entry + automatic exchange rates | ✅ Available |
| BCA | Transactions | e-Statement / CSV import | Planned |
| Stockbit | Holdings sync | KSEI AKSes CSV import | Planned |
| PayPal | Balances and transactions | API / CSV | Planned |
| Stripe | Available balances, pending balances, and payouts | API / CSV | Planned |
| Steam (CS2) | Inventory items and estimated market value | Inventory import / Market data | Planned |

Aegis is designed to support multiple integration methods, including official APIs, CSV imports, and manual data entry.

## Core Features

### 1. Unified Net Worth Tracking
- ✅ Consolidated net worth across multiple financial accounts.
- ✅ Multi-currency asset valuation, converted at the exchange rate of each date.
- ✅ Historical net worth tracking with a history chart.
- ✅ Breakdown by institution.
- Planned: total assets and liabilities overview (negative balances are already supported in the data model).

### 2. Financial Account Management
- ✅ Multiple accounts across banks, e-wallets, and brokers.
- ✅ Account balance tracking with daily historical snapshots.
- ✅ Stale-balance indicators.
- Planned: adding, editing, and archiving accounts from the dashboard (currently done with a seed script).

### 3. Transaction Management
- Planned: consolidated transaction history, income and expense categorization, filtering and search, internal transfer detection, duplicate prevention, and manual transaction management.

### 4. Portfolio Management
- ✅ Stock portfolio tracking (IDX, lots and shares).
- ✅ Quantity and average acquisition cost.
- ✅ Automatic market prices, refreshed every 5 minutes during IDX trading hours.
- ✅ Unrealized profit and loss per stock and in total.
- ✅ Brokerage account value (stocks + uninvested cash) recorded automatically.
- Planned: digital collectible valuation.

### 5. Data Integration
- ✅ Market data and exchange rates (Yahoo Finance), with graceful fallback to the last saved value.
- ✅ Manual balance and asset entry.
- Planned: external provider APIs, CSV import and processing, data normalization, import validation and error reporting.

### 6. Financial Intelligence
- ✅ Net worth performance over time.
- ✅ Currency conversion with historical rates.
- Planned: monthly income and expense reports, asset allocation analytics, currency exposure analysis, financial reconciliation.

## Technology Stack

| Component | Current | Planned |
|---|---|---|
| Backend | Python, FastAPI | |
| Database | PostgreSQL 16 (Docker) | |
| ORM | SQLAlchemy 2.0 (typed ORM) | |
| Database Migrations | Alembic | |
| Frontend | Single-page HTML/CSS/JavaScript dashboard served by FastAPI (no build step) | React, TypeScript, Recharts |
| Market Data | Yahoo Finance (prices and exchange rates) | |
| Background Processing | In-app refresh with throttling | Celery, Redis |
| Testing | Python `unittest` (66 tests, unit and database) | Pytest |
| Containerization | Docker Compose (database) | Full application containers |
| CI/CD | | GitHub Actions |

## Architecture

Aegis follows a **modular monolith architecture**: business domains are separated into modules (accounts, net worth, holdings, prices, exchange rates) inside one application with one database.

```text
                     AEGIS FINANCE
                           |
            Dashboard (HTML/CSS/JS, same origin)
                           |
                    FastAPI Backend
                           |
        +---------+--------+---------+-----------+
        |         |                  |           |
     API layer  Services          Models      Schemas
                  |
     +------------+-------------+--------------+
     |            |             |              |
 Net worth    Holdings      Prices      Exchange rates
     |            |             |              |
     +------------+------+------+--------------+
                         |                     |
                    PostgreSQL          Yahoo Finance
```

### Data Processing

1. Data is captured through manual entry or automatic market data refresh.
2. Input is validated (types, ranges, ownership, and database constraints).
3. Balances are stored as daily snapshots per account; brokerage accounts are valued automatically from holdings.
4. Foreign-currency balances are converted using the exchange rate in effect on each date.
5. Net worth and its history are calculated from the latest snapshot of every account.

## Financial Data Model

Aegis uses a normalized financial data model to support different asset classes and financial providers.

Implemented entities:

- **Users:** User identity.
- **Financial Sources:** Providers (banks, e-wallets, investment platforms).
- **Financial Accounts:** Bank accounts, e-wallets, and brokerage accounts, each with its own currency.
- **Account Balance Snapshots:** Daily account values, the basis of net worth history.
- **Assets:** Stocks and other asset types.
- **Asset Positions:** Asset ownership, quantity, average cost, and latest price.
- **Exchange Rates:** Daily currency rates to the base currency.

Planned entities: Source Connections, Transactions, Import Batches, Transfer Links, Asset Price History, and Liabilities.

Financial values are stored as `NUMERIC` and handled as `Decimal` end to end, never as floating-point numbers. The API returns money as strings so no precision is lost.

## Net Worth Calculation

```text
Net Worth = Σ (latest balance of each account × exchange rate to IDR)
```

Brokerage accounts are valued as:

```text
Account Value = Σ (Quantity × Market Price) + Uninvested Cash
```

Every balance keeps its original currency, and each conversion uses the exchange rate in effect on that date, so historical net worth reflects the rates at the time.

Planned: `Net Worth = Total Assets − Total Liabilities` with explicit liability accounts, and internal transfer detection to prevent double counting.

## Security

Current state:

- Runs locally and listens on `127.0.0.1` only. It is designed as a personal, single-user application on your own computer.
- Database credentials live in an untracked `.env` file; personal financial data stays in the local database and is never committed.
- Database constraints enforce data integrity (ownership, valid currencies, non-negative quantities, one value per account per day).

Planned security measures:

- Secure authentication and authorization.
- Password hashing using Argon2id.
- Encrypted external API credentials.
- HTTPS communication.
- User-level resource access control.
- Audit logging.
- API rate limiting.
- Database backups.
- CSV upload validation.

Aegis is designed as a read-only financial aggregation platform. It does not execute financial transactions, transfer funds, or perform investment operations.

## Development Roadmap

| Phase | Scope | Status |
|---|---|---|
| Phase 0 | Engineering foundation and infrastructure | ✅ Done (CI planned) |
| Phase 1 | Core backend and database | ✅ Done |
| Phase 2 | Financial calculation and analytics engine | 🟡 In progress: net worth, history, P&L, currency conversion done |
| Phase 3 | External integrations and CSV processing | 🟡 In progress: market prices and exchange rates done; CSV imports and provider APIs planned |
| Phase 4 | Frontend dashboard | 🟡 In progress: working dashboard; React frontend planned |
| Phase 5 | Testing, security, and deployment | 🟡 In progress: 66 automated tests; authentication and deployment planned |

## Getting Started

### Prerequisites

- Python 3.10+
- Docker Desktop
- Git

### 1. Start PostgreSQL

```bash
cd infrastructure
cp .env.example .env        # Windows: copy .env.example .env
# edit .env and set your own POSTGRES_PASSWORD
docker compose up -d
```

### 2. Install the backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Create the database tables

```bash
alembic upgrade head
```

### 4. Create your user and accounts

Edit the `ACCOUNTS` list at the top of `backend/scripts/seed.py` to match your banks, e-wallets, and brokers, then run:

```bash
python -m scripts.seed --email you@example.com
```

The script is safe to run again whenever you add an account.

### 5. Run the application

```bash
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000> for the dashboard, or <http://127.0.0.1:8000/docs> for the interactive API documentation.

Never commit secrets, API keys, database backups, or personal financial information to version control.

## Testing

```bash
cd backend
python -m unittest discover -s tests -t . -v
```

Current coverage:

- Model and schema integrity (UUID keys, `NUMERIC` money, timezone-aware timestamps).
- Database constraints, cascades, and ownership rules.
- Net worth and history calculations, including currency conversion.
- Portfolio valuation and profit/loss.
- Market data parsing and failure handling (no network needed).
- API endpoint behavior.

Database tests use the database configured in `infrastructure/.env`, roll back every change, and are skipped if PostgreSQL isn't running.

Planned: provider integration tests, CSV import validation, transaction idempotency, authorization tests, and performance benchmarks.

## Project Structure

```text
Aegis-Finance/
├── backend/
│   ├── app/
│   │   ├── api/          HTTP endpoints
│   │   ├── database/     engine, session, declarative base
│   │   ├── models/       SQLAlchemy models
│   │   ├── schemas/      request/response models
│   │   ├── services/     net worth, holdings, prices, exchange rates
│   │   └── web/          dashboard page
│   ├── migrations/       Alembic migrations
│   ├── scripts/          seed data, price check
│   ├── tests/
│   ├── alembic.ini
│   └── requirements.txt
├── infrastructure/
│   ├── docker-compose.yml
│   └── .env.example
├── docs/
├── .gitignore
└── README.md
```

## Project Goals

Aegis is developed as a practical software engineering project with an emphasis on:

- Backend architecture and API development.
- Database design and data integrity.
- External service integrations.
- Financial data processing.
- Asynchronous task processing.
- Full-stack application development.
- Software testing and production readiness.

The long-term goal is to build a reliable, extensible, and maintainable financial aggregation platform.

## Disclaimer

Aegis is an independent software project and is not affiliated with Stockbit, BCA, Jenius, Krom, DANA, PayPal, Stripe, Valve, Steam, or Yahoo.

Market prices and exchange rates come from Yahoo Finance's unofficial public endpoint and are usually delayed by about 15 minutes. External integrations are subject to provider availability, access permissions, and applicable terms of service.

Financial valuations are estimates and should not be considered official account statements or investment advice.

---

**Aegis Finance**  
*One platform. Every asset. One complete financial picture.*
