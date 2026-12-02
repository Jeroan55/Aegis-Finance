"""Request/response models for accounts and net worth.

Money is exchanged as Decimal; Pydantic serialises Decimal to a JSON string
(e.g. "12400000.00000000"), so no precision is lost to floating point.
"""

import uuid
from datetime import date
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
    balance: Decimal
    snapshot_date: date
    days_since_snapshot: int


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
        description="Active accounts not in the base currency; not included in the total."
    )


class HistoryPointRead(BaseModel):
    as_of_date: date
    total: Decimal


class NetWorthHistoryRead(BaseModel):
    currency: str
    points: list[HistoryPointRead]
