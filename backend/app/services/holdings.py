"""Stock holdings within a brokerage account (e.g. Stockbit).

Quantities are stored in shares. On the Indonesia Stock Exchange one lot is
100 shares; the API takes shares and the dashboard converts from lots.

A brokerage account's value is its stocks (at the latest price) plus the
uninvested cash in it (Stockbit's RDN). Whenever holdings, cash or prices
change, that value is saved as the account's balance snapshot for today, so
net worth and its history need no manual balance for the account.
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Asset, AssetPosition, FinancialAccount
from app.models.enums import AssetType
from app.services import prices
from app.services.net_worth import record_snapshot

LOT_SIZE = 100
_MONEY = Decimal("0.01")
_PCT = Decimal("0.01")


def _money(v: Decimal) -> Decimal:
    return v.quantize(_MONEY, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PositionView:
    symbol: str
    name: str
    quantity: Decimal
    average_price: Decimal
    current_price: Decimal | None
    current_price_date: date | None
    cost: Decimal
    market_value: Decimal | None
    gain: Decimal | None
    gain_pct: Decimal | None


@dataclass(frozen=True)
class HoldingsSummary:
    account_id: uuid.UUID
    account_name: str
    currency: str
    positions: list[PositionView]
    total_cost: Decimal
    total_value: Decimal
    total_gain: Decimal
    total_gain_pct: Decimal | None
    unpriced_symbols: list[str]
    cash_balance: Decimal | None
    account_value: Decimal


def compute_position(
    symbol: str,
    name: str,
    quantity: Decimal,
    average_price: Decimal,
    current_price: Decimal | None,
    current_price_date: date | None,
) -> PositionView:
    cost = quantity * average_price
    if current_price is None:
        value = gain = pct = None
    else:
        value = quantity * current_price
        gain = value - cost
        pct = (gain / cost * 100).quantize(_PCT, rounding=ROUND_HALF_UP) if cost else None
    return PositionView(
        symbol=symbol,
        name=name,
        quantity=quantity,
        average_price=average_price,
        current_price=current_price,
        current_price_date=current_price_date,
        cost=_money(cost),
        market_value=None if value is None else _money(value),
        gain=None if gain is None else _money(gain),
        gain_pct=pct,
    )


def summarize(
    account_id: uuid.UUID,
    account_name: str,
    currency: str,
    positions: list[PositionView],
    cash_balance: Decimal | None,
) -> HoldingsSummary:
    """Totals cover priced positions only, so an unpriced stock never shows as a loss.

    account_value = value of priced stocks + cash. Unpriced stocks are left out
    (and listed in unpriced_symbols) rather than guessed at.
    """
    priced = [p for p in positions if p.market_value is not None]
    priced_cost = sum((p.cost for p in priced), Decimal("0"))
    total_value = sum((p.market_value for p in priced), Decimal("0"))
    total_gain = total_value - priced_cost
    unpriced = [p.symbol for p in positions if p.market_value is None]

    return HoldingsSummary(
        account_id=account_id,
        account_name=account_name,
        currency=currency,
        positions=sorted(positions, key=lambda p: (p.market_value is None, -(p.market_value or 0), p.symbol)),
        total_cost=_money(sum((p.cost for p in positions), Decimal("0"))),
        total_value=_money(total_value),
        total_gain=_money(total_gain),
        total_gain_pct=(total_gain / priced_cost * 100).quantize(_PCT, rounding=ROUND_HALF_UP) if priced_cost else None,
        unpriced_symbols=unpriced,
        cash_balance=cash_balance,
        account_value=_money(total_value + (cash_balance or Decimal("0"))),
    )


# --------------------------------------------------------------------------
# Database access
# --------------------------------------------------------------------------


def get_owned_account(session: Session, user_id: uuid.UUID, account_id: uuid.UUID) -> FinancialAccount | None:
    return session.scalar(
        select(FinancialAccount).where(
            FinancialAccount.id == account_id,
            FinancialAccount.user_id == user_id,
        )
    )


def get_holdings(session: Session, account: FinancialAccount) -> HoldingsSummary:
    rows = session.execute(
        select(AssetPosition, Asset)
        .join(Asset, Asset.id == AssetPosition.asset_id)
        .where(AssetPosition.financial_account_id == account.id)
    ).all()
    positions = [
        compute_position(
            asset.symbol or asset.name,
            asset.name,
            position.quantity,
            position.average_cost,
            position.current_price,
            position.current_price_date,
        )
        for position, asset in rows
    ]
    return summarize(account.id, account.name, account.currency, positions, account.cash_balance)


def _find_stock(session: Session, symbol: str) -> Asset | None:
    return session.scalar(
        select(Asset).where(Asset.symbol == symbol, Asset.asset_type == AssetType.STOCK)
    )


def upsert_holding(
    session: Session,
    account: FinancialAccount,
    symbol: str,
    quantity: Decimal,
    average_price: Decimal,
    current_price: Decimal | None,
    current_price_date: date | None,
    name: str | None = None,
) -> AssetPosition:
    """Create or replace the account's position in `symbol`. Does not commit."""
    asset = _find_stock(session, symbol)
    if asset is None:
        asset = Asset(symbol=symbol, name=name or symbol, asset_type=AssetType.STOCK, currency=account.currency)
        session.add(asset)
        session.flush()
    elif name and asset.name == asset.symbol:
        asset.name = name  # replace the placeholder name with a real one

    position = session.scalar(
        select(AssetPosition).where(
            AssetPosition.financial_account_id == account.id,
            AssetPosition.asset_id == asset.id,
        )
    )
    if position is None:
        position = AssetPosition(financial_account_id=account.id, asset_id=asset.id)
        session.add(position)
    position.quantity = quantity
    position.average_cost = average_price
    position.current_price = current_price
    position.current_price_date = current_price_date if current_price is not None else None
    session.flush()
    return position


def delete_holding(session: Session, account: FinancialAccount, symbol: str) -> bool:
    """Remove the account's position in `symbol`. Returns False if there was none."""
    asset = _find_stock(session, symbol)
    if asset is None:
        return False
    position = session.scalar(
        select(AssetPosition).where(
            AssetPosition.financial_account_id == account.id,
            AssetPosition.asset_id == asset.id,
        )
    )
    if position is None:
        return False
    session.delete(position)
    session.flush()
    return True


# --------------------------------------------------------------------------
# Automatic account value, cash and prices
# --------------------------------------------------------------------------

AUTO_NOTE = "Automatic: stocks + RDN cash"


def record_account_value(
    session: Session, account: FinancialAccount, today: date | None = None, force: bool = False
) -> HoldingsSummary:
    """Save today's balance snapshot for the account as stocks + cash. Does not commit.

    Skipped while the account has neither holdings nor cash recorded, so a
    brokerage account that isn't being tracked through holdings is untouched.
    `force` records anyway, e.g. after the last stock is removed so the value
    drops instead of keeping yesterday's figure.
    """
    summary = get_holdings(session, account)
    if force or summary.positions or summary.cash_balance is not None:
        record_snapshot(session, account, today or date.today(), summary.account_value, AUTO_NOTE)
    return summary


def set_cash(session: Session, account: FinancialAccount, amount: Decimal | None) -> None:
    """Set (or clear, with None) the account's uninvested cash. Does not commit."""
    account.cash_balance = amount
    session.flush()


@dataclass(frozen=True)
class PriceRefresh:
    updated: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    skipped: bool = False   # True when throttled: this is the previous fetch's result
    fetched_at: datetime | None = None
    source: str = prices.SOURCE_NAME


# Don't hit Yahoo more than once a minute per account, however often the page asks.
MIN_REFRESH_SECONDS = 60
_last_refresh: dict[uuid.UUID, float] = {}
_last_result: dict[uuid.UUID, PriceRefresh] = {}
_refresh_lock = threading.Lock()


def refresh_prices(
    session: Session,
    account: FinancialAccount,
    fetcher: Callable[[list[str]], tuple[dict, dict]] | None = None,
    force: bool = False,
) -> PriceRefresh:
    """Fetch the latest price for every stock in the account, then save the account value.

    Stocks whose price can't be fetched keep their last saved price. Does not commit.
    """
    fetcher = fetcher or prices.fetch_quotes  # looked up at call time so tests can patch it
    now = time.monotonic()
    with _refresh_lock:
        last = _last_refresh.get(account.id)
        if not force and last is not None and now - last < MIN_REFRESH_SECONDS:
            previous = _last_result.get(account.id)
            return replace(previous, skipped=True) if previous else PriceRefresh(skipped=True)
        _last_refresh[account.id] = now

    rows = session.execute(
        select(AssetPosition, Asset)
        .join(Asset, Asset.id == AssetPosition.asset_id)
        .where(AssetPosition.financial_account_id == account.id, Asset.symbol.is_not(None))
    ).all()
    if not rows:
        return PriceRefresh()

    quotes, errors = fetcher([asset.symbol for _, asset in rows])
    updated = []
    for position, asset in rows:
        quote = quotes.get(asset.symbol)
        if quote is None:
            continue
        position.current_price = quote.price
        position.current_price_date = quote.as_of
        updated.append(asset.symbol)
    session.flush()
    record_account_value(session, account)
    result = PriceRefresh(updated=sorted(updated), failed=errors, fetched_at=datetime.now(timezone.utc))
    _last_result[account.id] = result
    return result
