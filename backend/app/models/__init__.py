"""Import every model so Base.metadata is complete (required by Alembic)."""

from app.models.account_balance_snapshot import AccountBalanceSnapshot
from app.models.asset import Asset
from app.models.asset_position import AssetPosition
from app.models.exchange_rate import ExchangeRate
from app.models.financial_account import FinancialAccount
from app.models.financial_source import FinancialSource
from app.models.user import User

__all__ = [
    "AccountBalanceSnapshot",
    "Asset",
    "AssetPosition",
    "ExchangeRate",
    "FinancialAccount",
    "FinancialSource",
    "User",
]
