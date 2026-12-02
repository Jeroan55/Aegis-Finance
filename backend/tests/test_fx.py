"""Currency conversion tests (e.g. PayPal in USD counted in IDR).

Run from the backend/ directory:

    python -m unittest discover -s tests -t . -v
"""

import unittest
import uuid
from datetime import date
from decimal import Decimal
from unittest import mock

from sqlalchemy.orm import Session

from app.api import fx as fx_api
from app.api import net_worth as net_worth_api
from app.models import AccountBalanceSnapshot, ExchangeRate, FinancialAccount, FinancialSource, User
from app.models.enums import FinancialAccountType, FinancialSourceType
from app.services import fx, prices
from app.services.fx import convert, load_rate_series, rate_on, save_rate
from app.services.net_worth import AccountInfo, SnapshotPoint, compute_history, compute_net_worth
from tests.test_models import _engine_or_none
from tests.test_prices import chart, respond

D = Decimal


def day(n):
    return date(2026, 12, n)


def account(name, currency="IDR", source="X"):
    return AccountInfo(uuid.uuid4(), name, "savings", currency, True, uuid.uuid5(uuid.NAMESPACE_DNS, source), source)


USD = [(day(1), D("16000")), (day(5), D("16500"))]


class RateLookupTests(unittest.TestCase):
    def test_rate_on_uses_latest_rate_on_or_before(self):
        self.assertEqual(D("16000"), rate_on(USD, day(1)))
        self.assertEqual(D("16000"), rate_on(USD, day(4)))
        self.assertEqual(D("16500"), rate_on(USD, day(30)))

    def test_rate_on_before_first_rate_uses_earliest(self):
        self.assertEqual(D("16000"), rate_on(USD, date(2026, 11, 1)))

    def test_rate_on_without_rates(self):
        self.assertIsNone(rate_on([], day(1)))

    def test_convert_rounds_to_cents(self):
        self.assertEqual(D("1950487.50"), convert(D("120.03"), D("16250")))
        self.assertEqual(D("16.25"), convert(D("0.001"), D("16250")))


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.bca = account("BCA Tahapan", source="BCA")
        self.paypal = account("PayPal", "USD", source="PayPal")

    def test_net_worth_converts_foreign_account(self):
        snaps = [SnapshotPoint(self.bca.id, day(1), D("10000000")), SnapshotPoint(self.paypal.id, day(2), D("100"))]
        result = compute_net_worth([self.bca, self.paypal], snaps, day(6), {"USD": USD})
        self.assertEqual(D("11650000.00"), result.total)
        pp = next(v for v in result.accounts if v.account.id == self.paypal.id)
        self.assertEqual((D("100"), "USD", D("16500"), D("1650000.00")),
                         (pp.native_balance, pp.native_currency, pp.fx_rate, pp.balance))
        bca = next(v for v in result.accounts if v.account.id == self.bca.id)
        self.assertIsNone(bca.fx_rate)
        self.assertEqual([], result.accounts_in_other_currencies)
        self.assertEqual([("USD", D("16500"), day(5))], [(r.currency, r.rate, r.rate_date) for r in result.exchange_rates])

    def test_net_worth_uses_rate_for_as_of_date(self):
        snaps = [SnapshotPoint(self.paypal.id, day(1), D("100"))]
        self.assertEqual(D("1600000.00"), compute_net_worth([self.paypal], snaps, day(3), {"USD": USD}).total)

    def test_foreign_account_without_any_rate_is_reported_not_counted(self):
        snaps = [SnapshotPoint(self.paypal.id, day(1), D("100"))]
        result = compute_net_worth([self.paypal], snaps, day(3), {})
        self.assertEqual(D("0"), result.total)
        self.assertEqual([self.paypal], result.accounts_in_other_currencies)
        self.assertEqual([], result.exchange_rates)

    def test_history_converts_with_rate_of_each_day_and_adds_rate_change_points(self):
        snaps = [SnapshotPoint(self.bca.id, day(1), D("1000000")), SnapshotPoint(self.paypal.id, day(2), D("100"))]
        points = compute_history([self.bca, self.paypal], snaps, rates={"USD": USD})
        self.assertEqual(
            [(day(1), D("1000000")), (day(2), D("2600000.00")), (day(5), D("2650000.00"))],
            [(p.as_of_date, p.total) for p in points],
        )

    def test_history_ignores_rate_days_before_first_balance(self):
        rates = {"USD": [(date(2026, 11, 1), D("15000")), (day(5), D("16500"))]}
        snaps = [SnapshotPoint(self.paypal.id, day(2), D("10"))]
        points = compute_history([self.paypal], snaps, rates=rates)
        self.assertEqual([day(2), day(5)], [p.as_of_date for p in points])
        self.assertEqual(D("150000.00"), points[0].total)

    def test_history_rupiah_only_unchanged(self):
        snaps = [SnapshotPoint(self.bca.id, day(1), D("100")), SnapshotPoint(self.bca.id, day(3), D("150"))]
        points = compute_history([self.bca], snaps, start=day(2), rates={"USD": USD})
        self.assertEqual([(day(2), D("100")), (day(3), D("150"))], [(p.as_of_date, p.total) for p in points])


class FetchTests(unittest.TestCase):
    def test_fetch_fx_rate_uses_pair_symbol_and_checks_currency(self):
        with mock.patch.object(prices.urllib.request, "urlopen", return_value=respond(chart(price=16250.5))) as urlopen:
            q = prices.fetch_fx_rate("usd")
        self.assertIn("/v8/finance/chart/USDIDR%3DX?", urlopen.call_args.args[0].full_url)
        self.assertEqual(D("16250.5"), q.price)
        self.assertEqual("USD/IDR", q.symbol)

        with mock.patch.object(prices.urllib.request, "urlopen", return_value=respond(chart(currency="USD"))):
            with self.assertRaises(prices.PriceError):
                prices.fetch_fx_rate("USD")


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
        source = FinancialSource(user=self.user, name="PayPal", source_type=FinancialSourceType.E_WALLET)
        self.paypal = FinancialAccount(
            user=self.user, financial_source=source, name="PayPal",
            account_type=FinancialAccountType.E_WALLET, currency="USD",
        )
        self.db.add_all([self.user, source, self.paypal])
        self.db.flush()
        # Exchange rates are shared data, so use a currency no real account uses.
        self.ccy = "Q" + "".join(chr(65 + (b % 26)) for b in uuid.uuid4().bytes[:2])
        self.paypal.currency = self.ccy
        self.db.flush()

    def tearDown(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def test_save_rate_replaces_same_day(self):
        save_rate(self.db, self.ccy, day(1), D("16000"))
        save_rate(self.db, self.ccy, day(1), D("16100"))
        save_rate(self.db, self.ccy, day(2), D("16200"))
        self.assertEqual({self.ccy: [(day(1), D("16100")), (day(2), D("16200"))]},
                         load_rate_series(self.db, {self.ccy, "IDR"}))
        self.assertEqual(2, self.db.query(ExchangeRate).filter_by(base_currency=self.ccy).count())

    def test_refresh_fetches_currencies_in_use_and_net_worth_converts(self):
        self.assertEqual({self.ccy}, fx.currencies_in_use(self.db, self.user.id))
        fake = lambda c: prices.Quote(f"{c}/IDR", D("16250"), date.today())  # noqa: E731
        with mock.patch.object(fx.prices, "fetch_fx_rate", side_effect=fake):
            result = fx_api.refresh_exchange_rates(force=True, db=self.db, user=self.user)
        self.assertEqual(D("16250"), result.updated[self.ccy].rate)

        self.db.add(AccountBalanceSnapshot(financial_account=self.paypal, as_of_date=date.today(), balance=D("120.50")))
        self.db.flush()
        nw = net_worth_api.get_net_worth(as_of=None, db=self.db, user=self.user)
        self.assertEqual(D("1958125.00"), nw.total)
        self.assertEqual(self.ccy, nw.accounts[0].native_currency)

    def test_refresh_failure_is_reported_and_nothing_saved(self):
        def boom(c):
            raise prices.PriceError(f"{c}/IDR: no data returned")

        result = fx.refresh_rates(self.db, {self.ccy}, fetcher=boom, force=True)
        self.assertIn(self.ccy, result.failed)
        self.assertEqual({self.ccy: []}, load_rate_series(self.db, {self.ccy}))


if __name__ == "__main__":
    unittest.main()
