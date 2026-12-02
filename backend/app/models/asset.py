import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Enum, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.enums import AssetType, enum_check, enum_values

if TYPE_CHECKING:
    from app.models.asset_position import AssetPosition


class Asset(Base):
    """A tradable or trackable instrument (e.g. BBRI, BMRI, IDR cash).

    Assets are a shared catalogue, not owned by a user; ownership is expressed
    through AssetPosition.
    """

    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint(enum_check("asset_type", AssetType), name="asset_type_valid"),
        # One asset per (symbol, type). Symbol leads so lookups by symbol use
        # this index. NULL symbols are allowed and never conflict.
        UniqueConstraint("symbol", "asset_type"),
        # Listed instruments must have a ticker; cash/funds/bonds/other may not.
        CheckConstraint(
            "asset_type NOT IN ('stock', 'etf') OR symbol IS NOT NULL",
            name="symbol_required_for_listed",
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )

    symbol: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    asset_type: Mapped[AssetType] = mapped_column(
        Enum(
            AssetType,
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

    description: Mapped[str | None] = mapped_column(
        Text,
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

    # Deleting an asset that is still held is blocked by the database.
    positions: Mapped[list["AssetPosition"]] = relationship(
        back_populates="asset",
        passive_deletes="all",
    )

    def __repr__(self):
        return f"<Asset(id={self.id}, symbol={self.symbol}, name={self.name})>"
