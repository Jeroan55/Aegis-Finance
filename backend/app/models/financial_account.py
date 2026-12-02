import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.enums import FinancialAccountType, enum_check, enum_values

if TYPE_CHECKING:
    from app.models.account_balance_snapshot import AccountBalanceSnapshot
    from app.models.asset_position import AssetPosition
    from app.models.financial_source import FinancialSource
    from app.models.user import User


class FinancialAccount(Base):
    """An individual account at a financial source (e.g. BCA Tahapan)."""

    __tablename__ = "financial_accounts"
    __table_args__ = (
        CheckConstraint(enum_check("account_type", FinancialAccountType), name="account_type_valid"),
        # (financial_source_id, user_id) must match an existing source owned by
        # the same user. No ON DELETE action: deleting a source that still has
        # accounts fails, while deleting a user cascades through both tables.
        ForeignKeyConstraint(
            ["financial_source_id", "user_id"],
            ["financial_sources.id", "financial_sources.user_id"],
            name="fk_financial_accounts_source_same_user",
        ),
        UniqueConstraint("financial_source_id", "name"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Indexed via the leading column of uq (financial_source_id, name).
    financial_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    account_type: Mapped[FinancialAccountType] = mapped_column(
        Enum(
            FinancialAccountType,
            native_enum=False,
            create_constraint=False,  # explicit, named CHECK in __table_args__
            length=30,
            values_callable=enum_values,
            validate_strings=True,
        ),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        default="IDR",
        server_default="IDR",
        nullable=False,
    )

    # Intended for a masked value or last digits only (e.g. "****1234").
    # Full account numbers should not be stored until field-level encryption
    # is in place.
    account_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    # Uninvested cash held in a brokerage account (e.g. Stockbit RDN). For
    # brokerage accounts the account's value is stocks + this cash, recorded
    # automatically as a balance snapshot. NULL = not tracked.
    cash_balance: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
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

    user: Mapped["User"] = relationship(back_populates="financial_accounts")

    financial_source: Mapped["FinancialSource"] = relationship(
        back_populates="financial_accounts",
        primaryjoin="foreign(FinancialAccount.financial_source_id) == FinancialSource.id",
    )

    positions: Mapped[list["AssetPosition"]] = relationship(
        back_populates="financial_account",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    balance_snapshots: Mapped[list["AccountBalanceSnapshot"]] = relationship(
        back_populates="financial_account",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AccountBalanceSnapshot.as_of_date",
    )

    def __repr__(self):
        return f"<FinancialAccount(id={self.id}, name={self.name})>"
