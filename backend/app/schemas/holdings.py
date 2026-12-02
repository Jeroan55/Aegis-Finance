"""Request/response models for stock holdings. Money and quantities are Decimal
(serialised as JSON strings) to avoid floating-point rounding."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

SYMBOL_PATTERN = r"^[A-Za-z0-9]{1,12}$"


class HoldingUpsert(BaseModel):
    quantity: Decimal = Field(gt=0, max_digits=24, decimal_places=8, description="Number of shares (1 lot = 100 shares).")
    average_price: Decimal = Field(ge=0, max_digits=24, decimal_places=8, description="Average buy price per share.")
    current_price: Decimal | None = Field(
        default=None, ge=0, max_digits=24, decimal_places=8, description="Latest price per share, if known."
    )
    current_price_date: date | None = Field(
        default=None, description="Date of current_price. Defaults to today when a price is given."
    )
    name: str | None = Field(default=None, max_length=150, description="Company name, e.g. Bank Rakyat Indonesia.")

    @field_validator("name")
    @classmethod
    def blank_name_is_none(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None


class PositionRead(BaseModel):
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


class HoldingsRead(BaseModel):
    account_id: uuid.UUID
    account_name: str
    currency: str
    positions: list[PositionRead]
    total_cost: Decimal
    total_value: Decimal = Field(description="Market value of priced positions.")
    total_gain: Decimal = Field(description="Gain or loss on priced positions.")
    total_gain_pct: Decimal | None
    unpriced_symbols: list[str] = Field(description="Positions without a price; excluded from value and gain.")
    cash_balance: Decimal | None = Field(description="Uninvested cash (e.g. Stockbit RDN); null if not tracked.")
    account_value: Decimal = Field(description="Stocks + cash; saved automatically as the account's balance.")


class CashUpdate(BaseModel):
    cash_balance: Decimal | None = Field(
        ge=0, max_digits=24, decimal_places=8, description="Uninvested cash, e.g. Stockbit RDN. Null stops tracking it."
    )


class CashRead(BaseModel):
    cash_balance: Decimal | None
    account_value: Decimal


class PriceRefreshRead(BaseModel):
    updated: list[str] = Field(description="Tickers whose price was updated.")
    failed: dict[str, str] = Field(description="Tickers that couldn't be fetched, with the reason. Their last saved price is kept.")
    skipped: bool = Field(description="True if prices were refreshed less than a minute ago; the previous result is returned.")
    fetched_at: datetime | None = Field(description="When prices were last fetched (UTC).")
    source: str
