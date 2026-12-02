"""add current price date to positions

Revision ID: cc35816a130e
Revises: 8d1944a01322
Create Date: 2026-12-02 14:23:53.319781

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cc35816a130e'
down_revision: Union[str, Sequence[str], None] = '8d1944a01322'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('asset_positions', sa.Column('current_price_date', sa.Date(), nullable=True))
    # Backfill any existing prices so the new check constraint holds.
    op.execute(
        "UPDATE asset_positions SET current_price_date = updated_at::date "
        "WHERE current_price IS NOT NULL AND current_price_date IS NULL"
    )
    op.create_check_constraint(
        op.f('ck_asset_positions_current_price_has_date'),
        'asset_positions',
        '(current_price IS NULL) = (current_price_date IS NULL)',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_asset_positions_current_price_has_date'), 'asset_positions', type_='check')
    op.drop_column('asset_positions', 'current_price_date')
