"""Net worth tests.

Run from the backend/ directory:

    python -m unittest discover -s tests -t . -v

CalculationTests need no database. DatabaseTests use the database from
infrastructure/.env, are skipped if it is unreachable, and roll back every
change.
"""

import unittest
import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import accounts as accounts_api
from app.api import net_worth as net_worth_api
from app.models import AccountBalanceSnapshot, FinancialAccount, FinancialSource, User
from app.models.enums import FinancialAccountType, FinancialSourceType
from app.schemas.net_worth import SnapshotCreate
from app.services.net_worth import (
    AccountInfo,
    SnapshotPoint,
    compute_history,
    compute_net_worth,
    get_net_worth,
    get_net_worth_history,
    record_snapshot,
)
from tests.test_models import _engine_or_none

D = Decimal


def account(name, source="BCA", currency="IDR", active=True, source_id=None):
    return AccountInfo(
        id=uuid.uuid4(),
        name=name,
        account_type="savings",
        currency=currency,
        is_active=active,
        source_id=source_id or uuid.uuid5(uuid.NAMESPACE_DNS, source),
        source_name=source,
    )


def snap(acc, day, amount):
    return SnapshotPoint(acc.id, date(2026, 12, day), D(amount))


class CalculationTests(unittest.TestCase):
    def setUp(self):
        self.bca = account("BCA Tahapan", "BCA")
        self.stockbit = account("Stockbit", "Stockbit")

    def test_uses_latest_snapshot_per_account(self):
        snaps = [
            snap(self.bca, 1, "10000000"),
            snap(self.bca, 5, "12400000"),
            snap(self.stockbit, 3, "25000000.50"),
        ]
        result = compute_net_worth([self.bca, self.stockbit], snaps, date(2026, 12, 10))
        self.assertEqual(D("37400000.50"), result.total)
        bca_value = next(v for v in result.accounts if v.account.id == self.bca.id)
        self.assertEqual(date(2026, 12, 5), bca_value.snapshot_date)
        self.assertEqual(5, bca_value.days_since_snapshot)

    def test_ignores_snapshots_after_as_of(self):
        snaps = [snap(self.bca, 1, "100"), snap(self.bca, 20, "999")]
        result = compute_net_worth([self.bca], snaps, date(2026, 12, 10))
        self.assertEqual(D("100"), result.total)

    def test_breakdown_by_source(self):
        bca_2 = account("BCA Giro", "BCA")
        snaps = [snap(self.bca, 1, "100"), snap(bca_2, 1, "50"), snap(self.stockbit, 1, "500")]
        result = compute_net_worth([self.bca, bca_2, self.stockbit], snaps, date(2026, 12, 1))
        self.assertEqual(
            [("Stockbit", D("500")), ("BCA", D("150"))],
            [(s.source_name, s.total) for s in result.by_source],
        )

    def test_reports_missing_inactive_and_foreign_currency_separately(self):
        no_snapshot = account("Empty", "Jago")
        closed = account("Closed", "Mandiri", active=False)
        usd = account("USD Saver", "BCA", currency="USD")
        snaps = [snap(self.bca, 1, "100"), snap(closed, 1, "999"), snap(usd, 1, "10")]
        result = compute_net_worth([self.bca, no_snapshot, closed, usd], snaps, date(2026, 12, 2))
        self.assertEqual(D("100"), result.total)
        self.assertEqual([no_snapshot], result.accounts_without_snapshot)
        self.assertEqual([usd], result.accounts_in_other_currencies)
        self.assertNotIn(closed.id, [v.account.id for v in result.accounts])

    def test_empty(self):
        result = compute_net_worth([], [], date(2026, 12, 1))
        self.assertEqual(D("0"), result.total)
        self.assertEqual([], result.accounts)

    def test_history_carries_values_forward(self):
        snaps = [
            snap(self.bca, 1, "100"),
            snap(self.stockbit, 3, "500"),
            snap(self.bca, 5, "150"),
        ]
        points = compute_history([self.bca, self.stockbit], snaps)
        self.assertEqual(
            [(1, D("100")), (3, D("600")), (5, D("650"))],
            [(p.as_of_date.day, p.total) for p in points],
        )

    def test_history_same_day_snapshots_make_one_point(self):
        snaps = [snap(self.bca, 1, "100"), snap(self.stockbit, 1, "500")]
        points = compute_history([self.bca, self.stockbit], snaps)
        self.assertEqual([(1, D("600"))], [(p.as_of_date.day, p.total) for p in points])

    def test_history_start_includes_carried_forward_value(self):
        snaps = [snap(self.bca, 1, "100"), snap(self.bca, 10, "200")]
        points = compute_history([self.bca], snaps, start=date(2026, 12, 5))
        self.assertEqual(
            [(5, D("100")), (10, D("200"))],
            [(p.as_of_date.day, p.total) for p in points],
        )

    def test_history_start_after_all_snapshots(self):
        snaps = [snap(self.bca, 1, "100")]
        points = compute_history([self.bca], snaps, start=date(2026, 12, 5))
        self.assertEqual([(5, D("100"))], [(p.as_of_date.day, p.total) for p in points])

    def test_history_end_excludes_later_snapshots(self):
        snaps = [snap(self.bca, 1, "100"), snap(self.bca, 10, "200")]
        points = compute_history([self.bca], snaps, end=date(2026, 12, 5))
        self.assertEqual([(1, D("100"))], [(p.as_of_date.day, p.total) for p in points])

    def test_history_excludes_foreign_currency(self):
        usd = account("USD Saver", currency="USD")
        snaps = [snap(self.bca, 1, "100"), snap(usd, 2, "10")]
        points = compute_history([self.bca, usd], snaps)
        self.assertEqual([(1, D("100"))], [(p.as_of_date.day, p.total) for p in points])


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
        self.db = Session(bind=self.connection, join_transaction_mode="create_savepoint")
        self.user = User(email=f"{uuid.uuid4().hex}@test.local", password_hash="!")
        bca = FinancialSource(user=self.user, name="BCA", source_type=FinancialSourceType.BANK)
        stockbit = FinancialSource(
            user=self.user, name="Stockbit", source_type=FinancialSourceType.INVESTMENT_PLATFORM
        )
        self.bca = FinancialAccount(
            user=self.user, financial_source=bca, name="BCA Tahapan",
            account_type=FinancialAccountType.SAVINGS,
        )
        self.stockbit = FinancialAccount(
            user=self.user, financial_source=stockbit, name="Stockbit",
            account_type=FinancialAccountType.BROKERAGE,
        )
        self.db.add_all([self.user, bca, stockbit, self.bca, self.stockbit])
        self.db.flush()

    def tearDown(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def test_record_snapshot_updates_same_day(self):
        record_snapshot(self.db, self.bca, date(2026, 12, 1), D("100"), None)
        record_snapshot(self.db, self.bca, date(2026, 12, 1), D("150"), "corrected")
        rows = self.db.query(AccountBalanceSnapshot).filter_by(financial_account_id=self.bca.id).all()
        self.assertEqual(1, len(rows))
        self.assertEqual(D("150"), rows[0].balance)
        self.assertEqual("corrected", rows[0].note)

    def test_duplicate_day_rejected_by_database(self):
        self.db.add(AccountBalanceSnapshot(financial_account=self.bca, as_of_date=date(2026, 12, 1), balance=1))
        self.db.add(AccountBalanceSnapshot(financial_account=self.bca, as_of_date=date(2026, 12, 1), balance=2))
        with self.assertRaises(IntegrityError):
            self.db.flush()
        self.db.rollback()

    def test_net_worth_and_history_from_database(self):
        record_snapshot(self.db, self.bca, date(2026, 12, 1), D("12400000"), None)
        record_snapshot(self.db, self.stockbit, date(2026, 12, 1), D("25000000.12345678"), None)
        record_snapshot(self.db, self.bca, date(2026, 12, 3), D("12000000"), None)

        summary = get_net_worth(self.db, self.user.id, date(2026, 12, 2))
        self.assertEqual(D("37400000.12345678"), summary.total)

        summary = get_net_worth(self.db, self.user.id, date(2026, 12, 5))
        self.assertEqual(D("37000000.12345678"), summary.total)

        history = get_net_worth_history(self.db, self.user.id)
        self.assertEqual(
            [(date(2026, 12, 1), D("37400000.12345678")), (date(2026, 12, 3), D("37000000.12345678"))],
            [(p.as_of_date, p.total) for p in history],
        )

    def test_deleting_account_removes_its_snapshots(self):
        record_snapshot(self.db, self.bca, date(2026, 12, 1), D("100"), None)
        account_id = self.bca.id
        self.db.delete(self.bca)
        self.db.flush()
        remaining = self.db.query(AccountBalanceSnapshot).filter_by(financial_account_id=account_id).count()
        self.assertEqual(0, remaining)

    def test_endpoints(self):
        today = date.today()
        accounts_api.record_balance(
            self.bca.id, SnapshotCreate(balance=D("12400000")), db=self.db, user=self.user
        )
        listed = accounts_api.list_accounts(db=self.db, user=self.user)
        bca_row = next(a for a in listed if a.id == self.bca.id)
        self.assertEqual(D("12400000"), bca_row.latest_balance)
        self.assertEqual(today, bca_row.latest_balance_date)

        result = net_worth_api.get_net_worth(as_of=None, db=self.db, user=self.user)
        self.assertEqual(D("12400000"), result.total)
        self.assertEqual(["Stockbit"], [a.name for a in result.accounts_without_snapshot])

        history = net_worth_api.get_net_worth_history(start=None, end=None, db=self.db, user=self.user)
        self.assertEqual(1, len(history.points))

    def test_endpoint_rejects_other_users_account_and_future_dates(self):
        other = User(email=f"{uuid.uuid4().hex}@test.local", password_hash="!")
        self.db.add(other)
        self.db.flush()
        with self.assertRaises(HTTPException) as ctx:
            accounts_api.record_balance(
                self.bca.id, SnapshotCreate(balance=D("1")), db=self.db, user=other
            )
        self.assertEqual(404, ctx.exception.status_code)

        with self.assertRaises(HTTPException) as ctx:
            accounts_api.record_balance(
                self.bca.id,
                SnapshotCreate(balance=D("1"), as_of_date=date(2999, 1, 1)),
                db=self.db,
                user=self.user,
            )
        self.assertEqual(422, ctx.exception.status_code)


if __name__ == "__main__":
    unittest.main()
