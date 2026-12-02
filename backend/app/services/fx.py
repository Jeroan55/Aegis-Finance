"""Exchange rates for converting non-Rupiah accounts (e.g. PayPal in USD) to IDR.

Rates come from Yahoo Finance (see app.services.prices) and are stored once per
currency per day. A balance is converted with the rate for its own date, so
history reflects the exchange rate at the time, not today's.
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ExchangeRate, FinancialAccount
from app.services import prices

BASE_CURRENCY = "IDR"
_CENT = Decimal("0.01")

RateSeries = list[tuple[date, Decimal]]  # sorted by date


def rate_on(series: RateSeries, day: date) -> Decimal | None:
    """The rate in effect on `day`: the latest one on or before it.

    If every known rate is later than `day` (e.g. history from before the first
    rate was saved), the earliest known rate is used, as the best available
    estimate. None only when there are no rates at all.
    """
    if not series:
        return None
    chosen = None
    for rate_date, rate in series:
        if rate_date <= day:
            chosen = rate
        else:
            break
    return chosen if chosen is not None else series[0][1]


def convert(amount: Decimal, rate: Decimal) -> Decimal:
    """Convert to the base currency, rounded to the cent."""
    return (amount * rate).quantize(_CENT, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------------------
# Database access
# --------------------------------------------------------------------------


def load_rate_series(
    session: Session, currencies: set[str], end: date | None = None
) -> dict[str, RateSeries]:
    """All stored rates to BASE_CURRENCY for each currency, oldest first."""
    foreign = {c for c in currencies if c != BASE_CURRENCY}
    if not foreign:
        return {}
    query = select(ExchangeRate.base_currency, ExchangeRate.rate_date, ExchangeRate.rate).where(
        ExchangeRate.base_currency.in_(foreign),
        ExchangeRate.quote_currency == BASE_CURRENCY,
    )
    if end is not None:
        query = query.where(ExchangeRate.rate_date <= end)
    series: dict[str, RateSeries] = {c: [] for c in foreign}
    for currency, rate_date, rate in session.execute(query.order_by(ExchangeRate.rate_date)):
        series[currency].append((rate_date, rate))
    return series


def save_rate(session: Session, base: str, day: date, rate: Decimal) -> ExchangeRate:
    """Store the base->IDR rate for `day`, replacing any rate already saved for that day."""
    row = session.scalar(
        select(ExchangeRate).where(
            ExchangeRate.base_currency == base,
            ExchangeRate.quote_currency == BASE_CURRENCY,
            ExchangeRate.rate_date == day,
        )
    )
    if row is None:
        row = ExchangeRate(base_currency=base, quote_currency=BASE_CURRENCY, rate_date=day, rate=rate)
        session.add(row)
    else:
        row.rate = rate
    session.flush()
    return row


def currencies_in_use(session: Session, user_id: uuid.UUID) -> set[str]:
    """Non-IDR currencies of the user's active accounts."""
    rows = session.scalars(
        select(FinancialAccount.currency).where(
            FinancialAccount.user_id == user_id,
            FinancialAccount.is_active.is_(True),
            FinancialAccount.currency != BASE_CURRENCY,
        )
    )
    return set(rows)


@dataclass(frozen=True)
class FxRefresh:
    updated: dict[str, prices.Quote] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    skipped: bool = False
    fetched_at: datetime | None = None


# Exchange rates move slowly enough for personal net worth; refresh at most
# every 10 minutes however often the dashboard asks.
MIN_REFRESH_SECONDS = 600
_last_refresh: dict[frozenset, float] = {}
_last_result: dict[frozenset, FxRefresh] = {}
_lock = threading.Lock()


def refresh_rates(
    session: Session,
    currencies: set[str],
    fetcher: Callable[[str], prices.Quote] | None = None,
    force: bool = False,
) -> FxRefresh:
    """Fetch today's rate for each currency and store it. Does not commit."""
    fetcher = fetcher or prices.fetch_fx_rate  # looked up at call time so tests can patch it
    key = frozenset(c for c in currencies if c != BASE_CURRENCY)
    if not key:
        return FxRefresh()
    now = time.monotonic()
    with _lock:
        last = _last_refresh.get(key)
        if not force and last is not None and now - last < MIN_REFRESH_SECONDS:
            previous = _last_result.get(key)
            return FxRefresh(previous.updated, previous.failed, True, previous.fetched_at) if previous else FxRefresh(skipped=True)
        _last_refresh[key] = now

    updated: dict[str, prices.Quote] = {}
    failed: dict[str, str] = {}
    for currency in sorted(key):
        try:
            quote = fetcher(currency)
        except prices.PriceError as exc:
            failed[currency] = str(exc)
            continue
        save_rate(session, currency, quote.as_of, quote.price)
        updated[currency] = quote
    result = FxRefresh(updated=updated, failed=failed, fetched_at=datetime.now(timezone.utc))
    with _lock:
        _last_result[key] = result
    return result
