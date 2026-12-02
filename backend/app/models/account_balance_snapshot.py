import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.financial_account import FinancialAccount


class AccountBalanceSnapshot(Base):
    """The total value of one financial account on one date.

    For a bank account this is the balance; for an investment account it is
    the total portfolio value. Amounts are in the account's currency.
    Negative values are allowed so liabilities (e.g. a credit card) can be
    tracked later without a schema change.
    """

    __tablename__ = "account_balance_snapshots"
    __table_args__ = (
        # One value per account per day; recording the same day again updates it.
        # Leading column also serves as the index for account lookups.
        UniqueConstraint("financial_account_id", "as_of_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )

    financial_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "financial_accounts.id",
            ondelete="CASCADE",
            # Explicit: the convention-generated name exceeds PostgreSQL's
            # 63-character limit and would be silently truncated.
            name="fk_account_balance_snapshots_financial_account_id",
        ),
        nullable=False,
    )

    as_of_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    balance: Mapped[Decimal] = mapped_column(
        Numeric(24, 8),
        nullable=False,
    )

    note: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    financial_account: Mapped["FinancialAccount"] = relationship(
        back_populates="balance_snapshots"
    )

    def __repr__(self):
        return (
            f"<AccountBalanceSnapshot(account={self.financial_account_id}, "
            f"as_of_date={self.as_of_date}, balance={self.balance})>"
        )
