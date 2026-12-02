import uuid
from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import FinancialAccount, User
from app.models.enums import FinancialAccountType
from app.schemas.holdings import (
    SYMBOL_PATTERN,
    CashRead,
    CashUpdate,
    HoldingsRead,
    HoldingUpsert,
    PositionRead,
    PriceRefreshRead,
)
from app.services import holdings as service

router = APIRouter(prefix="/accounts/{account_id}", tags=["holdings"])

Symbol = Path(pattern=SYMBOL_PATTERN, description="Ticker, e.g. BBRI")


def _brokerage_account(db: Session, user: User, account_id: uuid.UUID) -> FinancialAccount:
    account = service.get_owned_account(db, user.id, account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if account.account_type != FinancialAccountType.BROKERAGE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Holdings can only be recorded for brokerage accounts.",
        )
    return account


@router.get("/holdings", response_model=HoldingsRead)
def get_holdings(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Stocks held in the account, with value, gain or loss, and cash."""
    account = _brokerage_account(db, user, account_id)
    return HoldingsRead.model_validate(asdict(service.get_holdings(db, account)))


@router.put("/holdings/{symbol}", response_model=PositionRead)
def put_holding(
    account_id: uuid.UUID,
    payload: HoldingUpsert,
    symbol: str = Symbol,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Set the holding for one stock (creates it, or replaces the existing figures)."""
    account = _brokerage_account(db, user, account_id)
    price_date = payload.current_price_date
    if payload.current_price is not None and price_date is None:
        price_date = date.today()
    if price_date is not None and price_date > date.today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="current_price_date cannot be in the future.",
        )
    symbol = symbol.upper()
    service.upsert_holding(
        db, account, symbol, payload.quantity, payload.average_price,
        payload.current_price, price_date, payload.name,
    )
    summary = service.record_account_value(db, account)
    db.commit()
    return next(p for p in summary.positions if p.symbol == symbol)


@router.delete("/holdings/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holding(
    account_id: uuid.UUID,
    symbol: str = Symbol,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Remove a stock from the account (e.g. after selling all of it)."""
    account = _brokerage_account(db, user, account_id)
    if not service.delete_holding(db, account, symbol.upper()):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No holding for that symbol.")
    service.record_account_value(db, account, force=True)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/cash", response_model=CashRead)
def put_cash(
    account_id: uuid.UUID,
    payload: CashUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Set the uninvested cash in a brokerage account (e.g. Stockbit RDN)."""
    account = _brokerage_account(db, user, account_id)
    service.set_cash(db, account, payload.cash_balance)
    summary = service.record_account_value(db, account, force=True)
    db.commit()
    return CashRead(cash_balance=summary.cash_balance, account_value=summary.account_value)


@router.post("/prices/refresh", response_model=PriceRefreshRead)
def refresh_prices(
    account_id: uuid.UUID,
    force: bool = Query(default=False, description="Fetch even if prices were refreshed under a minute ago."),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Fetch the latest price of every stock in the account and update its value.

    Uses Yahoo Finance (unofficial; usually ~15 minutes delayed). Stocks that
    can't be fetched keep their last saved price.
    """
    account = _brokerage_account(db, user, account_id)
    result = service.refresh_prices(db, account, force=force)
    db.commit()
    return PriceRefreshRead.model_validate(asdict(result))
