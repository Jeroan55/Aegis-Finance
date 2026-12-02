import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.asset import Asset
    from app.models.financial_account import FinancialAccount

# NUMERIC(24, 8): up to 16 integer digits (covers IDR values in the
# quadrillions) and 8 decimal places (fractional units, fee-adjusted costs).
QUANTITY_TYPE = Numeric(24, 8)
PRICE_TYPE = Numeric(24, 8)


class AssetPosition(Base):
    """The current holding of one asset within one financial account.

    average_cost and current_price are per unit, in the asset's currency.
    """

    __tablename__ = "asset_positions"
    __table_args__ = (
        # One position per asset per account; buys/sells update this row.
        UniqueConstraint("financial_account_id", "asset_id"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        CheckConstraint("average_cost >= 0", name="average_cost_non_negative"),
        CheckConstraint(
            "current_price IS NULL OR current_price >= 0",
            name="current_price_non_negative",
        ),
        CheckConstraint(
            "(current_price IS NULL) = (current_price_date IS NULL)",
            name="current_price_has_date",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )

    # Indexed via the leading column of the unique constraint above.
    financial_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("financial_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )

    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )

    quantity: Mapped[Decimal] = mapped_column(
        QUANTITY_TYPE,
        nullable=False,
    )

    average_cost: Mapped[Decimal] = mapped_column(
        PRICE_TYPE,
        nullable=False,
    )

    # Latest known market price; NULL until a price has been recorded.
    current_price: Mapped[Decimal | None] = mapped_column(
        PRICE_TYPE,
        nullable=True,
    )

    # The date current_price applies to, so stale prices can be flagged.
    current_price_date: Mapped[date | None] = mapped_column(
        Date,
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

    financial_account: Mapped["FinancialAccount"] = relationship(back_populates="positions")

    asset: Mapped["Asset"] = relationship(back_populates="positions")

    def __repr__(self):
        return (
            f"<AssetPosition(id={self.id}, account={self.financial_account_id}, "
            f"asset={self.asset_id}, quantity={self.quantity})>"
        )
