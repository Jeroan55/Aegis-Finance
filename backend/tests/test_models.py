"""Model and database foundation tests.

Run from the backend/ directory:

    python -m unittest discover -s tests -t . -v

The metadata tests need no database. The database tests run against the
database configured in infrastructure/.env and are skipped if it is not
reachable. Every database test runs inside a transaction that is rolled back,
so no data is left behind.
"""

import unittest
import uuid
import warnings
from decimal import Decimal

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, SAWarning
from sqlalchemy.orm import Session, configure_mappers

from app.config import DATABASE_URL
from app.database.base import Base
from app.models import Asset, AssetPosition, FinancialAccount, FinancialSource, User
from app.models.enums import AssetType, FinancialAccountType, FinancialSourceType

EXPECTED_TABLES = {
    "account_balance_snapshots",
    "users",
    "financial_sources",
    "financial_accounts",
    "assets",
    "exchange_rates",
    "asset_positions",
}


class MetadataTests(unittest.TestCase):
    def test_all_tables_registered(self):
        self.assertEqual(EXPECTED_TABLES, set(Base.metadata.tables))

    def test_mappers_configure_without_warnings(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", SAWarning)
            configure_mappers()

    def test_money_columns_are_numeric_not_float(self):
        table = Base.metadata.tables["asset_positions"]
        for name in ("quantity", "average_cost", "current_price"):
            column_type = table.c[name].type
            self.assertEqual("NUMERIC", column_type.__visit_name__.upper(), name)
            self.assertEqual((24, 8), (column_type.precision, column_type.scale), name)

    def test_timestamps_are_timezone_aware(self):
        for table in Base.metadata.sorted_tables:
            for name in ("created_at", "updated_at"):
                self.assertTrue(table.c[name].type.timezone, f"{table.name}.{name}")

    def test_uuid_primary_keys(self):
        for table in Base.metadata.sorted_tables:
            self.assertEqual(["id"], [c.name for c in table.primary_key.columns])
            self.assertEqual("UUID", table.c.id.type.__visit_name__.upper(), table.name)


def _engine_or_none():
    try:
        engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 3})
    except ImportError:  # database driver not installed
        return None
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        engine.dispose()
        return None
    return engine


class DatabaseTests(unittest.TestCase):
    engine = None

    @classmethod
    def setUpClass(cls):
        cls.engine = _engine_or_none()
        if cls.engine is None:
            raise unittest.SkipTest("PostgreSQL is not reachable; database tests skipped.")

    @classmethod
    def tearDownClass(cls):
        if cls.engine is not None:
            cls.engine.dispose()

    def setUp(self):
        self.connection = self.engine.connect()
        self.transaction = self.connection.begin()
        self.session = Session(bind=self.connection, join_transaction_mode="create_savepoint")

    def tearDown(self):
        self.session.close()
        self.transaction.rollback()
        self.connection.close()

    # helpers -----------------------------------------------------------------

    def _user(self, email=None):
        user = User(email=email or f"{uuid.uuid4().hex}@test.local", password_hash="x")
        self.session.add(user)
        return user

    def _portfolio(self):
        user = self._user()
        source = FinancialSource(
            user=user, name="Stockbit", source_type=FinancialSourceType.INVESTMENT_PLATFORM
        )
        account = FinancialAccount(
            user=user,
            financial_source=source,
            name="Stockbit RDN",
            account_type=FinancialAccountType.BROKERAGE,
        )
        asset = Asset(symbol=f"T{uuid.uuid4().hex[:6].upper()}", name="Test", asset_type=AssetType.STOCK)
        position = AssetPosition(
            financial_account=account,
            asset=asset,
            quantity=Decimal("1500"),
            average_cost=Decimal("4325.12345678"),
        )
        self.session.add_all([source, account, asset, position])
        self.session.flush()
        return user, source, account, asset, position

    # tests -------------------------------------------------------------------

    def test_schema_matches_models(self):
        inspector = inspect(self.connection)
        self.assertTrue(EXPECTED_TABLES.issubset(set(inspector.get_table_names())))
        for table in Base.metadata.sorted_tables:
            db_columns = {c["name"] for c in inspector.get_columns(table.name)}
            self.assertEqual(set(table.c.keys()), db_columns, table.name)

    def test_orm_round_trip_and_defaults(self):
        _, _, account, _, position = self._portfolio()
        self.session.refresh(account)
        self.session.refresh(position)
        self.assertTrue(account.is_active)
        self.assertEqual("IDR", account.currency)
        self.assertIsNotNone(account.created_at.tzinfo)
        self.assertEqual(Decimal("4325.12345678"), position.average_cost)
        self.assertIsInstance(position.quantity, Decimal)
        self.assertIs(FinancialAccountType.BROKERAGE, account.account_type)

    def test_account_cannot_use_another_users_source(self):
        _, source, _, _, _ = self._portfolio()
        other_user = self._user()
        self.session.flush()
        self.session.add(
            FinancialAccount(
                user_id=other_user.id,
                financial_source_id=source.id,
                name="Not mine",
                account_type=FinancialAccountType.SAVINGS,
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()
        self.session.rollback()

    def test_one_position_per_asset_per_account(self):
        _, _, account, asset, _ = self._portfolio()
        self.session.add(
            AssetPosition(financial_account=account, asset=asset, quantity=1, average_cost=1)
        )
        with self.assertRaises(IntegrityError):
            self.session.flush()
        self.session.rollback()

    def test_deleting_user_cascades_to_positions(self):
        user, _, account, asset, _ = self._portfolio()
        account_id = account.id
        self.session.delete(user)
        self.session.flush()
        self.session.expire_all()
        remaining = self.session.scalars(
            select(AssetPosition).where(AssetPosition.financial_account_id == account_id)
        ).all()
        self.assertEqual([], remaining)
        # Shared catalogue data is untouched.
        self.assertIsNotNone(self.session.get(Asset, asset.id))


if __name__ == "__main__":
    unittest.main()
