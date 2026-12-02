"""Net worth from account balance snapshots.

Rules:
- An account's value on a date is its most recent snapshot on or before that
  date (values carry forward until a new snapshot is recorded).
- Accounts in other currencies (e.g. PayPal in USD) are converted to
  BASE_CURRENCY with the exchange rate in effect on that date. An account
  whose currency has no stored rate at all is reported separately instead.
- Current net worth counts active accounts only. Before deactivating a closed
  account, record a final balance of 0 so history and current totals agree.

The calculations are pure functions over plain data so they can be tested
without a database; the load_* functions do the querying.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AccountBalanceSnapshot, FinancialAccount, FinancialSource
from app.services.fx import BASE_CURRENCY, RateSeries, convert, load_rate_series, rate_on


@dataclass(frozen=True)
class AccountInfo:
    id: uuid.UUID
    name: str
    account_type: str
    currency: str
    is_active: bool
    source_id: uuid.UUID
    source_name: str


@dataclass(frozen=True)
class SnapshotPoint:
    account_id: uuid.UUID
    as_of_date: date
    balance: Decimal


@dataclass(frozen=True)
class AccountValue:
    account: AccountInfo
    balance: Decimal  # in BASE_CURRENCY
    snapshot_date: date
    days_since_snapshot: int
    native_balance: Decimal  # in the account's own currency
    native_currency: str
    fx_rate: Decimal | None  # None for base-currency accounts


@dataclass(frozen=True)
class RateUsed:
    currency: str
    rate: Decimal
    rate_date: date


@dataclass(frozen=True)
class SourceTotal:
    source_id: uuid.UUID
    source_name: str
    total: Decimal


@dataclass(frozen=True)
class NetWorthSummary:
    as_of: date
    currency: str
    total: Decimal
    accounts: list[AccountValue]
    by_source: list[SourceTotal]
    accounts_without_snapshot: list[AccountInfo] = field(default_factory=list)
    accounts_in_other_currencies: list[AccountInfo] = field(default_factory=list)  # no rate available
    exchange_rates: list[RateUsed] = field(default_factory=list)


@dataclass(frozen=True)
class HistoryPoint:
    as_of_date: date
    total: Decimal


# --------------------------------------------------------------------------
# Pure calculations
# --------------------------------------------------------------------------


def _rate_date(series: RateSeries, day: date) -> date:
    chosen = series[0][0]
    for rate_date, _ in series:
        if rate_date <= day:
            chosen = rate_date
    return chosen


def compute_net_worth(
    accounts: list[AccountInfo],
    snapshots: list[SnapshotPoint],
    as_of: date,
    rates: dict[str, RateSeries] | None = None,
) -> NetWorthSummary:
    """Net worth on `as_of` from each active account's latest snapshot."""
    rates = rates or {}
    latest: dict[uuid.UUID, SnapshotPoint] = {}
    for snap in snapshots:
        if snap.as_of_date > as_of:
            continue
        current = latest.get(snap.account_id)
        if current is None or snap.as_of_date > current.as_of_date:
            latest[snap.account_id] = snap

    values: list[AccountValue] = []
    missing: list[AccountInfo] = []
    other_currency: list[AccountInfo] = []
    source_totals: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    source_names: dict[uuid.UUID, str] = {}

    for account in sorted(accounts, key=lambda a: (a.source_name, a.name)):
        if not account.is_active:
            continue
        foreign = account.currency != BASE_CURRENCY
        series = rates.get(account.currency) or []
        if foreign and not series:
            other_currency.append(account)
            continue
        snap = latest.get(account.id)
        if snap is None:
            missing.append(account)
            continue
        rate = rate_on(series, as_of) if foreign else None
        value = convert(snap.balance, rate) if foreign else snap.balance
        values.append(
            AccountValue(
                account=account,
                balance=value,
                snapshot_date=snap.as_of_date,
                days_since_snapshot=(as_of - snap.as_of_date).days,
                native_balance=snap.balance,
                native_currency=account.currency,
                fx_rate=rate,
            )
        )
        source_totals[account.source_id] += value
        source_names[account.source_id] = account.source_name

    by_source = sorted(
        (SourceTotal(sid, source_names[sid], total) for sid, total in source_totals.items()),
        key=lambda s: s.total,
        reverse=True,
    )

    return NetWorthSummary(
        as_of=as_of,
        currency=BASE_CURRENCY,
        total=sum((v.balance for v in values), Decimal("0")),
        accounts=values,
        by_source=by_source,
        accounts_without_snapshot=missing,
        accounts_in_other_currencies=other_currency,
        exchange_rates=[
            RateUsed(currency, rate_on(series, as_of), _rate_date(series, as_of))
            for currency, series in sorted(rates.items())
            if series and any(a.currency == currency and a.is_active for a in accounts)
        ],
    )


def compute_history(
    accounts: list[AccountInfo],
    snapshots: list[SnapshotPoint],
    start: date | None = None,
    end: date | None = None,
    rates: dict[str, RateSeries] | None = None,
) -> list[HistoryPoint]:
    """Net worth on every date where a balance or exchange rate changed, carrying values forward.

    All accounts are included, active or not, because history describes the
    past. Foreign-currency balances are converted with the rate on each date;
    accounts whose currency has no rate at all are left out. If `start` is
    given and earlier snapshots exist, the series begins with the
    carried-forward value on `start`.
    """
    rates = rates or {}
    currency_of = {
        a.id: a.currency for a in accounts if a.currency == BASE_CURRENCY or rates.get(a.currency)
    }
    relevant = sorted(
        (s for s in snapshots if s.account_id in currency_of and (end is None or s.as_of_date <= end)),
        key=lambda s: s.as_of_date,
    )
    if not relevant:
        return []

    first_day = relevant[0].as_of_date
    foreign = {c for c in currency_of.values() if c != BASE_CURRENCY}
    rate_days = {
        d for c in foreign for d, _ in rates[c] if d >= first_day and (end is None or d <= end)
    }
    days = sorted({s.as_of_date for s in relevant} | rate_days)

    latest: dict[uuid.UUID, Decimal] = {}

    def total(day: date) -> Decimal:
        result = Decimal("0")
        for account_id, native in latest.items():
            currency = currency_of[account_id]
            result += native if currency == BASE_CURRENCY else convert(native, rate_on(rates[currency], day))
        return result

    points: list[HistoryPoint] = []
    start_emitted = start is None
    i = 0
    for day in days:
        if not start_emitted and day > start:
            # First change after `start`: emit the carried-forward value on `start`.
            if latest:
                points.append(HistoryPoint(start, total(start)))
            start_emitted = True
        while i < len(relevant) and relevant[i].as_of_date == day:
            latest[relevant[i].account_id] = relevant[i].balance
            i += 1
        if latest and (start is None or day >= start):
            start_emitted = True
            points.append(HistoryPoint(day, total(day)))

    if not start_emitted and latest:
        # Every change is before `start`: the value on `start` is the last known one.
        points.append(HistoryPoint(start, total(start)))

    return points


# --------------------------------------------------------------------------
# Database access
# --------------------------------------------------------------------------


def load_accounts(session: Session, user_id: uuid.UUID) -> list[AccountInfo]:
    rows = session.execute(
        select(FinancialAccount, FinancialSource.name)
        .join(FinancialSource, FinancialSource.id == FinancialAccount.financial_source_id)
        .where(FinancialAccount.user_id == user_id)
    ).all()
    return [
        AccountInfo(
            id=account.id,
            name=account.name,
            account_type=account.account_type.value,
            currency=account.currency,
            is_active=account.is_active,
            source_id=account.financial_source_id,
            source_name=source_name,
        )
        for account, source_name in rows
    ]


def load_latest_snapshots(
    session: Session, account_ids: list[uuid.UUID], as_of: date
) -> list[SnapshotPoint]:
    """The most recent snapshot on or before `as_of` for each account."""
    if not account_ids:
        return []
    rows = session.execute(
        select(
            AccountBalanceSnapshot.financial_account_id,
            AccountBalanceSnapshot.as_of_date,
            AccountBalanceSnapshot.balance,
        )
        .where(
            AccountBalanceSnapshot.financial_account_id.in_(account_ids),
            AccountBalanceSnapshot.as_of_date <= as_of,
        )
        .distinct(AccountBalanceSnapshot.financial_account_id)
        .order_by(
            AccountBalanceSnapshot.financial_account_id,
            AccountBalanceSnapshot.as_of_date.desc(),
        )
    ).all()
    return [SnapshotPoint(*row) for row in rows]


def load_snapshots(
    session: Session, account_ids: list[uuid.UUID], end: date | None = None
) -> list[SnapshotPoint]:
    """Every snapshot for the accounts, up to `end` if given."""
    if not account_ids:
        return []
    query = select(
        AccountBalanceSnapshot.financial_account_id,
        AccountBalanceSnapshot.as_of_date,
        AccountBalanceSnapshot.balance,
    ).where(AccountBalanceSnapshot.financial_account_id.in_(account_ids))
    if end is not None:
        query = query.where(AccountBalanceSnapshot.as_of_date <= end)
    rows = session.execute(query.order_by(AccountBalanceSnapshot.as_of_date)).all()
    return [SnapshotPoint(*row) for row in rows]


def get_net_worth(session: Session, user_id: uuid.UUID, as_of: date) -> NetWorthSummary:
    accounts = load_accounts(session, user_id)
    snapshots = load_latest_snapshots(session, [a.id for a in accounts], as_of)
    rates = load_rate_series(session, {a.currency for a in accounts})
    return compute_net_worth(accounts, snapshots, as_of, rates)


def get_net_worth_history(
    session: Session,
    user_id: uuid.UUID,
    start: date | None = None,
    end: date | None = None,
) -> list[HistoryPoint]:
    accounts = load_accounts(session, user_id)
    snapshots = load_snapshots(session, [a.id for a in accounts], end)
    rates = load_rate_series(session, {a.currency for a in accounts}, end)
    return compute_history(accounts, snapshots, start, end, rates)


def record_snapshot(
    session: Session,
    account: FinancialAccount,
    as_of_date: date,
    balance: Decimal,
    note: str | None,
) -> AccountBalanceSnapshot:
    """Create the account's snapshot for `as_of_date`, or update it if one exists.

    Does not commit; the caller owns the transaction.
    """
    snapshot = session.scalar(
        select(AccountBalanceSnapshot).where(
            AccountBalanceSnapshot.financial_account_id == account.id,
            AccountBalanceSnapshot.as_of_date == as_of_date,
        )
    )
    if snapshot is None:
        snapshot = AccountBalanceSnapshot(
            financial_account_id=account.id,
            as_of_date=as_of_date,
            balance=balance,
            note=note,
        )
        session.add(snapshot)
    else:
        snapshot.balance = balance
        snapshot.note = note
    session.flush()
    return snapshot
