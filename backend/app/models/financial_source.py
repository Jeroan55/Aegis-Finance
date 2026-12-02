import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.enums import FinancialSourceType, enum_check, enum_values

if TYPE_CHECKING:
    from app.models.financial_account import FinancialAccount
    from app.models.user import User


class FinancialSource(Base):
    """A financial institution or platform (e.g. BCA, Stockbit) for one user.

    This is the *provider*, not the import method. How data arrives (CSV,
    manual entry, ...) belongs to a future import-management module.
    """

    __tablename__ = "financial_sources"
    __table_args__ = (
        CheckConstraint(enum_check("source_type", FinancialSourceType), name="source_type_valid"),
        # A user cannot register the same provider name twice. Also serves as
        # the index for user_id lookups (leading column).
        UniqueConstraint("user_id", "name"),
        # Target for the composite FK on financial_accounts, which guarantees
        # an account and its source always belong to the same user.
        UniqueConstraint("id", "user_id"),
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
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    source_type: Mapped[FinancialSourceType] = mapped_column(
        Enum(
            FinancialSourceType,
            native_enum=False,
            create_constraint=False,  # explicit, named CHECK in __table_args__
            length=30,
            values_callable=enum_values,
            validate_strings=True,
        ),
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

    user: Mapped["User"] = relationship(back_populates="financial_sources")

    # Deleting a source that still has accounts is blocked by the database;
    # passive_deletes="all" stops the ORM from trying to null out the FK.
    financial_accounts: Mapped[list["FinancialAccount"]] = relationship(
        back_populates="financial_source",
        primaryjoin="FinancialSource.id == foreign(FinancialAccount.financial_source_id)",
        passive_deletes="all",
    )

    def __repr__(self):
        return f"<FinancialSource(id={self.id}, name={self.name})>"
