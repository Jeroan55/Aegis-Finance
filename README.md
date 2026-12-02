# Aegis Finance

A self-hosted personal net worth tracker. It brings bank accounts, e-wallets and
a stock portfolio together in one dashboard, so you can see your total net
worth and how it changes over time.

![Dashboard (sample data)](docs/dashboard-sample.png)

*The screenshot uses made-up sample data.*

## Features

- **Net worth across every account**: banks, e-wallets and brokerage accounts,
  with a breakdown by institution and a history chart.
- **Stock portfolio**: record holdings in lots with your average price, and see
  each stock's market value and gain or loss.
- **Live prices**: IDX stock prices refresh every 5 minutes during trading hours.
  The brokerage account's value (stocks + uninvested cash) is recorded
  automatically, so it never needs a manual balance.
- **Multi-currency**: balances in other currencies (e.g. a USD PayPal balance)
  are converted to IDR at the exchange rate of each day, so history stays
  accurate.
- **Exact money handling**: amounts are stored as `NUMERIC` and handled as
  `Decimal` end to end; JSON returns them as strings to avoid floating-point
  rounding.

## Tech stack

Python 3.10+ · FastAPI · SQLAlchemy 2.0 · Alembic · PostgreSQL 16 (Docker) ·
plain HTML/CSS/JavaScript dashboard (no build step, no external scripts).

## Getting started

Prerequisites: Python 3.10 or newer, and Docker Desktop.

**1. Start PostgreSQL**

```bash
cd infrastructure
cp .env.example .env        # Windows: copy .env.example .env
# edit .env and set your own POSTGRES_PASSWORD
docker compose up -d
```

**2. Install the backend**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

**3. Create the database tables**

```bash
alembic upgrade head
```

**4. Create your user and accounts**

Edit the `ACCOUNTS` list at the top of `backend/scripts/seed.py` to match your
banks, e-wallets and brokers, then:

```bash
python -m scripts.seed --email you@example.com
```

The script is safe to run again whenever you add an account.

**5. Run it**

```bash
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000> for the dashboard, or <http://127.0.0.1:8000/docs>
for the interactive API documentation.

## Tests

```bash
cd backend
python -m unittest discover -s tests -t . -v
```

Database tests use the database configured in `infrastructure/.env` and roll
back every change. They are skipped if PostgreSQL isn't running.

## How it works

- **Balance snapshots**: each account's value is recorded per day. An
  account's value on any date is its latest snapshot on or before that date,
  and net worth is the sum across accounts.
- **Brokerage accounts** are valued as stocks (quantity × latest price) plus
  cash, and that value is saved as the day's snapshot whenever holdings, cash
  or prices change.
- **Exchange rates** are stored once per currency per day. Each balance is
  converted with the rate in effect on its own date.

## Project structure

```text
backend/
  app/
    api/         HTTP endpoints
    models/      SQLAlchemy models
    schemas/     request/response models
    services/    net worth, holdings, prices, exchange rates
    web/         the dashboard page
  migrations/    Alembic migrations
  scripts/       seed data, price check
  tests/
infrastructure/  Docker Compose for PostgreSQL
```

## Limitations

- **Single user, no login.** The server listens on `127.0.0.1` only and is meant
  to run on your own computer. Don't expose it to a network as it is.
- **Market data comes from Yahoo Finance's unofficial public endpoint** (usually
  about 15 minutes delayed). If it stops working, prices can still be typed in
  manually.
- **Balances are entered manually** (except brokerage accounts, which are
  calculated from holdings).
