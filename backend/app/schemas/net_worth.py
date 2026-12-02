"""Request/response models for accounts and net worth.

Money is exchanged as Decimal; Pydantic serialises Decimal to a JSON string
(e.g. "12400000.00000000"), so no precision is lost to floating point.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class AccountSummary(BaseModel):
    id: uuid.UUID
    name: str
    account_type: str
    currency: str
    is_active: bool
    source_id: uuid.UUID
    source_name: str


class AccountWithLatestBalance(AccountSummary):
    latest_balance: Decimal | None
    latest_balance_date: date | None


class SnapshotCreate(BaseModel):
    as_of_date: date | None = Field(
        default=None,
        description="Date the balance applies to. Defaults to today. Cannot be in the future.",
    )
    balance: Decimal = Field(
        max_digits=24,
        decimal_places=8,
        description="Account value in the account's currency, e.g. 12400000 for Rp 12.400.000.",
    )
    note: str | None = Field(default=None, max_length=255)


class SnapshotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    financial_account_id: uuid.UUID
    as_of_date: date
    balance: Decimal
    note: str | None


class AccountValueRead(BaseModel):
    account: AccountSummary
    balance: Decimal = Field(description="Value in the base currency (IDR); used in the total.")
    snapshot_date: date
    days_since_snapshot: int
    native_balance: Decimal = Field(description="Balance in the account's own currency.")
    native_currency: str
    fx_rate: Decimal | None = Field(description="Rate used to convert to IDR; null for IDR accounts.")


class RateUsedRead(BaseModel):
    currency: str
    rate: Decimal = Field(description="IDR per one unit of `currency`.")
    rate_date: date


class SourceTotalRead(BaseModel):
    source_id: uuid.UUID
    source_name: str
    total: Decimal


class NetWorthRead(BaseModel):
    as_of: date
    currency: str
    total: Decimal
    accounts: list[AccountValueRead]
    by_source: list[SourceTotalRead]
    accounts_without_snapshot: list[AccountSummary] = Field(
        description="Active accounts with no balance recorded yet; not included in the total."
    )
    accounts_in_other_currencies: list[AccountSummary] = Field(
        description="Active accounts in a currency with no exchange rate yet; not included in the total."
    )
    exchange_rates: list[RateUsedRead] = Field(description="Exchange rates used for conversion.")


class HistoryPointRead(BaseModel):
    as_of_date: date
    total: Decimal


class NetWorthHistoryRead(BaseModel):
    currency: str
    points: list[HistoryPointRead]


class FxRateRead(BaseModel):
    rate: Decimal
    as_of: date


class FxRefreshRead(BaseModel):
    updated: dict[str, FxRateRead] = Field(description="Currencies whose rate was fetched, e.g. {'USD': {...}}.")
    failed: dict[str, str] = Field(description="Currencies that couldn't be fetched, with the reason.")
    skipped: bool = Field(description="True if rates were refreshed recently; the previous result is returned.")
    fetched_at: datetime | None
