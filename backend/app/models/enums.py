"""Classification enums shared by the ORM models.

Stored as VARCHAR + CHECK constraint (not native PostgreSQL ENUM types), so
adding a value later is a simple constraint swap in a migration rather than
an ALTER TYPE.
"""

import enum


class FinancialSourceType(str, enum.Enum):
    BANK = "bank"
    INVESTMENT_PLATFORM = "investment_platform"
    E_WALLET = "e_wallet"
    OTHER = "other"


class FinancialAccountType(str, enum.Enum):
    SAVINGS = "savings"
    CHECKING = "checking"
    BROKERAGE = "brokerage"
    E_WALLET = "e_wallet"
    OTHER = "other"


class AssetType(str, enum.Enum):
    STOCK = "stock"
    ETF = "etf"
    MUTUAL_FUND = "mutual_fund"
    BOND = "bond"
    CASH = "cash"
    OTHER = "other"


def enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    """Persist enum *values* ("bank"), not member names ("BANK")."""
    return [member.value for member in enum_cls]


def enum_check(column: str, enum_cls: type[enum.Enum]) -> str:
    """SQL for a CHECK constraint restricting `column` to the enum's values."""
    values = ", ".join(f"'{v}'" for v in enum_values(enum_cls))
    return f"{column} IN ({values})"
