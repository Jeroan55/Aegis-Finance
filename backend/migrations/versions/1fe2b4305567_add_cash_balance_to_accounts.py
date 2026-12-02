"""add cash balance to accounts

Revision ID: 1fe2b4305567
Revises: cc35816a130e
Create Date: 2026-12-02 14:39:58.410070

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1fe2b4305567'
down_revision: Union[str, Sequence[str], None] = 'cc35816a130e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('financial_accounts', sa.Column('cash_balance', sa.Numeric(precision=24, scale=8), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('financial_accounts', 'cash_balance')
