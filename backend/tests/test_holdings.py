"""Stock holdings tests.

Run from the backend/ directory:

    python -m unittest discover -s tests -t . -v
"""

import unittest
import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api import holdings as holdings_api
from app.models import AccountBalanceSnapshot, Asset, AssetPosition, FinancialAccount, FinancialSource, User
from app.models.enums import FinancialAccountType, FinancialSourceType
from app.schemas.holdings import CashUpdate, HoldingUpsert
from app.services.holdings import (
    AUTO_NOTE,
    compute_position,
    get_holdings,
    record_account_value,
    refresh_prices,
    summarize,
    upsert_holding,
)
from app.services.prices import Quote
from tests.test_models import _engine_or_none

D = Decimal


class CalculationTests(unittest.TestCase):
    def test_gain(self):
        p = compute_position("BBRI", "BRI", D("1500"), D("4325"), D("4410"), date(2026, 12, 2))
        self.assertEqual(D("6487500.00"), p.cost)
        self.assertEqual(D("6615000.00"), p.market_value)
        self.assertEqual(D("127500.00"), p.gain)
        self.assertEqual(D("1.97"), p.gain_pct)

    def test_loss(self):
        p = compute_position("BMRI", "Mandiri", D("500"), D("6100"), D("5800"), date(2026, 12, 2))
        self.assertEqual(D("-150000.00"), p.gain)
        self.assertEqual(D("-4.92"), p.gain_pct)

    def test_unpriced(self):
        p = compute_position("SMGR", "SMGR", D("100"), D("4000"), None, None)
        self.assertIsNone(p.market_value)
        self.assertIsNone(p.gain)
        self.assertEqual(D("400000.00"), p.cost)

    def test_fractional_average_price_rounds_money_to_cents(self):
        p = compute_position("BBRI", "BRI", D("300"), D("4325.333333"), D("4400"), date(2026, 12, 2))
        self.assertEqual(D("1297600.00"), p.cost)

    def test_summary_totals_and_account_value_includes_cash(self):
        a = compute_position("BBRI", "BRI", D("1500"), D("4325"), D("4410"), date(2026, 12, 2))
        b = compute_position("BMRI", "Mandiri", D("500"), D("6100"), D("5800"), date(2026, 12, 2))
        s = summarize(uuid.uuid4(), "Stockbit", "IDR", [b, a], D("485000"))
        self.assertEqual(D("9515000.00"), s.total_value)
        self.assertEqual(D("-22500.00"), s.total_gain)
        self.assertEqual(D("10000000.00"), s.account_value)
        self.assertEqual(["BBRI", "BMRI"], [p.symbol for p in s.positions])  # largest value first

    def test_summary_excludes_unpriced_and_skips_reconciliation(self):
        a = compute_position("BBRI", "BRI", D("100"), D("4000"), D("4400"), date(2026, 12, 2))
        u = compute_position("SMGR", "SMGR", D("100"), D("4000"), None, None)
        s = summarize(uuid.uuid4(), "Stockbit", "IDR", [a, u], None)
        self.assertEqual(D("440000.00"), s.total_value)
        self.assertEqual(D("40000.00"), s.total_gain)
        self.assertEqual(D("10.00"), s.total_gain_pct)
        self.assertEqual(D("800000.00"), s.total_cost)
        self.assertEqual(["SMGR"], s.unpriced_symbols)
        self.assertEqual(D("440000.00"), s.account_value)  # unpriced stock not guessed at
        self.assertEqual("SMGR", s.positions[-1].symbol)

    def test_empty_summary(self):
        s = summarize(uuid.uuid4(), "Stockbit", "IDR", [], None)
        self.assertEqual(D("0.00"), s.total_value)
        self.assertIsNone(s.total_gain_pct)
        self.assertEqual(D("0.00"), s.account_value)

    def test_input_validation(self):
        with self.assertRaises(ValidationError):
            HoldingUpsert(quantity=D("0"), average_price=D("1"))
        with self.assertRaises(ValidationError):
            HoldingUpsert(quantity=D("100"), average_price=D("-1"))
        self.assertIsNone(HoldingUpsert(quantity=D("100"), average_price=D("1"), name="  ").name)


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
        stockbit = FinancialSource(user=self.user, name="Stockbit", source_type=FinancialSourceType.INVESTMENT_PLATFORM)
        bca = FinancialSource(user=self.user, name="BCA", source_type=FinancialSourceType.BANK)
        self.broker = FinancialAccount(
            user=self.user, financial_source=stockbit, name="Stockbit", account_type=FinancialAccountType.BROKERAGE
        )
        self.savings = FinancialAccount(
            user=self.user, financial_source=bca, name="BCA Tahapan", account_type=FinancialAccountType.SAVINGS
        )
        self.db.add_all([self.user, stockbit, bca, self.broker, self.savings])
        self.db.flush()
        # A unique ticker per test so the shared asset catalogue never collides with real data.
        self.ticker = "T" + uuid.uuid4().hex[:8].upper()

    def tearDown(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def _put(self, symbol, **fields):
        return holdings_api.put_holding(
            self.broker.id, HoldingUpsert(**fields), symbol=symbol, db=self.db, user=self.user
        )

    def test_put_creates_then_replaces(self):
        created = self._put(self.ticker.lower(), quantity=D("1500"), average_price=D("4325"),
                            current_price=D("4410"), name="Test Bank")
        self.assertEqual(self.ticker, created.symbol)
        self.assertEqual(date.today(), created.current_price_date)
        self.assertEqual(D("127500.00"), created.gain)

        updated = self._put(self.ticker, quantity=D("2000"), average_price=D("4300"))
        self.assertIsNone(updated.current_price)
        self.assertIsNone(updated.current_price_date)
        self.assertEqual(1, self.db.query(AssetPosition).filter_by(financial_account_id=self.broker.id).count())
        self.assertEqual(1, self.db.query(Asset).filter_by(symbol=self.ticker).count())

    def _todays_snapshot(self):
        return self.db.query(AccountBalanceSnapshot).filter_by(
            financial_account_id=self.broker.id, as_of_date=date.today()
        ).one_or_none()

    def test_account_value_recorded_automatically(self):
        self._put(self.ticker, quantity=D("1000"), average_price=D("4000"), current_price=D("4500"))
        self.assertEqual(D("4500000"), self._todays_snapshot().balance)

        cash = holdings_api.put_cash(self.broker.id, CashUpdate(cash_balance=D("500000")), db=self.db, user=self.user)
        self.assertEqual(D("5000000.00"), cash.account_value)
        self.assertEqual(D("5000000"), self._todays_snapshot().balance)
        self.assertEqual(AUTO_NOTE, self._todays_snapshot().note)

        result = holdings_api.get_holdings(self.broker.id, db=self.db, user=self.user)
        self.assertEqual(D("500000"), result.cash_balance)
        self.assertEqual(D("5000000.00"), result.account_value)

        # Selling everything drops the value to the cash alone.
        holdings_api.delete_holding(self.broker.id, symbol=self.ticker, db=self.db, user=self.user)
        self.assertEqual(D("500000"), self._todays_snapshot().balance)

    def test_refresh_prices_updates_positions_and_value(self):
        other = "U" + uuid.uuid4().hex[:8].upper()
        self._put(self.ticker, quantity=D("1000"), average_price=D("4000"), current_price=D("4100"))
        self._put(other, quantity=D("100"), average_price=D("1000"), current_price=D("900"))
        day = date.today()

        def fake_fetch(symbols):
            self.assertEqual(sorted([self.ticker, other]), sorted(symbols))
            return {self.ticker: Quote(self.ticker, D("4500"), day)}, {other: f"{other}: no data"}

        result = refresh_prices(self.db, self.broker, fetcher=fake_fetch, force=True)
        self.assertEqual([self.ticker], result.updated)
        self.assertIn(other, result.failed)
        summary = get_holdings(self.db, self.broker)
        prices_now = {p.symbol: p.current_price for p in summary.positions}
        self.assertEqual(D("4500"), prices_now[self.ticker])
        self.assertEqual(D("900"), prices_now[other])  # failed fetch keeps the last price
        self.assertEqual(D("4590000"), self._todays_snapshot().balance)

        # A second call within a minute is throttled and fetches nothing.
        again = refresh_prices(self.db, self.broker, fetcher=lambda s: self.fail("should not fetch"))
        self.assertTrue(again.skipped)
        self.assertEqual(result.fetched_at, again.fetched_at)  # previous result is reported
        self.assertEqual([self.ticker], again.updated)

    def test_brokerage_without_holdings_or_cash_gets_no_automatic_snapshot(self):
        record_account_value(self.db, self.broker)
        self.assertIsNone(self._todays_snapshot())

    def test_delete(self):
        self._put(self.ticker, quantity=D("100"), average_price=D("1"))
        holdings_api.delete_holding(self.broker.id, symbol=self.ticker, db=self.db, user=self.user)
        self.assertEqual(0, self.db.query(AssetPosition).filter_by(financial_account_id=self.broker.id).count())
        with self.assertRaises(HTTPException) as ctx:
            holdings_api.delete_holding(self.broker.id, symbol=self.ticker, db=self.db, user=self.user)
        self.assertEqual(404, ctx.exception.status_code)

    def test_rejects_non_brokerage_other_user_and_future_price_date(self):
        with self.assertRaises(HTTPException) as ctx:
            holdings_api.get_holdings(self.savings.id, db=self.db, user=self.user)
        self.assertEqual(422, ctx.exception.status_code)

        other = User(email=f"{uuid.uuid4().hex}@test.local", password_hash="!")
        self.db.add(other)
        self.db.flush()
        with self.assertRaises(HTTPException) as ctx:
            holdings_api.get_holdings(self.broker.id, db=self.db, user=other)
        self.assertEqual(404, ctx.exception.status_code)

        with self.assertRaises(HTTPException) as ctx:
            self._put(self.ticker, quantity=D("100"), average_price=D("1"),
                      current_price=D("2"), current_price_date=date(2999, 1, 1))
        self.assertEqual(422, ctx.exception.status_code)

    def test_placeholder_name_replaced_by_real_name(self):
        upsert_holding(self.db, self.broker, self.ticker, D("100"), D("1"), None, None)
        upsert_holding(self.db, self.broker, self.ticker, D("100"), D("1"), None, None, name="Real Name")
        self.assertEqual("Real Name", self.db.query(Asset).filter_by(symbol=self.ticker).one().name)


if __name__ == "__main__":
    unittest.main()
