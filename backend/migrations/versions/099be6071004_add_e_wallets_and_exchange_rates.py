"""add e-wallets and exchange rates

Revision ID: 099be6071004
Revises: 1fe2b4305567
Create Date: 2026-12-02 15:22:33.849070

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '099be6071004'
down_revision: Union[str, Sequence[str], None] = '1fe2b4305567'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Allow the new "e_wallet" type (e.g. DANA, PayPal).
    op.drop_constraint(op.f('ck_financial_sources_source_type_valid'), 'financial_sources', type_='check')
    op.create_check_constraint(op.f('ck_financial_sources_source_type_valid'), 'financial_sources', "source_type IN ('bank', 'investment_platform', 'e_wallet', 'other')")
    op.drop_constraint(op.f('ck_financial_accounts_account_type_valid'), 'financial_accounts', type_='check')
    op.create_check_constraint(op.f('ck_financial_accounts_account_type_valid'), 'financial_accounts', "account_type IN ('savings', 'checking', 'brokerage', 'e_wallet', 'other')")

    op.create_table('exchange_rates',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('base_currency', sa.String(length=3), nullable=False),
    sa.Column('quote_currency', sa.String(length=3), nullable=False),
    sa.Column('rate_date', sa.Date(), nullable=False),
    sa.Column('rate', sa.Numeric(precision=24, scale=8), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("base_currency ~ '^[A-Z]{3}$'", name=op.f('ck_exchange_rates_base_currency_iso_format')),
    sa.CheckConstraint("quote_currency ~ '^[A-Z]{3}$'", name=op.f('ck_exchange_rates_quote_currency_iso_format')),
    sa.CheckConstraint('rate > 0', name=op.f('ck_exchange_rates_rate_positive')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exchange_rates')),
    sa.UniqueConstraint('base_currency', 'quote_currency', 'rate_date', name=op.f('uq_exchange_rates_base_currency_quote_currency_rate_date'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('exchange_rates')
    # Fails if any e_wallet rows exist; change or remove them before downgrading.
    op.drop_constraint(op.f('ck_financial_accounts_account_type_valid'), 'financial_accounts', type_='check')
    op.create_check_constraint(op.f('ck_financial_accounts_account_type_valid'), 'financial_accounts', "account_type IN ('savings', 'checking', 'brokerage', 'other')")
    op.drop_constraint(op.f('ck_financial_sources_source_type_valid'), 'financial_sources', type_='check')
    op.create_check_constraint(op.f('ck_financial_sources_source_type_valid'), 'financial_sources', "source_type IN ('bank', 'investment_platform', 'other')")
