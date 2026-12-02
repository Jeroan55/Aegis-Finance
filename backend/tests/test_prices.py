"""Price fetcher tests. No network: responses are saved examples of Yahoo's format."""

import io
import json
import unittest
import urllib.error
from datetime import date
from decimal import Decimal
from unittest import mock

from app.services import prices
from app.services.prices import PriceError, fetch_quote, fetch_quotes, parse_chart_response

# 2026-12-02 09:00:00 UTC = 16:00 WIB on 2 Dec.
TS = 1796202000


def chart(price=4410.0, currency="IDR", ts=TS):
    return {"chart": {"result": [{"meta": {
        "currency": currency, "symbol": "BBRI.JK", "exchangeName": "JKT",
        "regularMarketPrice": price, "regularMarketTime": ts,
        "exchangeTimezoneName": "Asia/Jakarta", "gmtoffset": 25200,
    }}], "error": None}}


NOT_FOUND = {"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found, symbol may be delisted"}}}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def respond(payload):
    return FakeResponse(json.dumps(payload).encode())


class ParseTests(unittest.TestCase):
    def test_parses_price_and_jakarta_date(self):
        q = parse_chart_response("BBRI", chart())
        self.assertEqual(Decimal("4410"), q.price)
        self.assertEqual("4410", str(q.price))  # no "4.41E+3" or "4410.0"
        self.assertEqual(date(2026, 12, 2), q.as_of)

    def test_date_uses_jakarta_time_not_utc(self):
        # 2026-12-02 18:30 UTC is already 3 Dec 01:30 in Jakarta.
        q = parse_chart_response("BBRI", chart(ts=1796236200))
        self.assertEqual(date(2026, 12, 3), q.as_of)

    def test_keeps_fractional_prices(self):
        self.assertEqual(Decimal("52.5"), parse_chart_response("X", chart(price=52.5)).price)

    def test_errors(self):
        for payload, fragment in [
            (NOT_FOUND, "symbol may be delisted"),
            (chart(currency="USD"), "unexpected currency"),
            (chart(price=None), "no price"),
            (chart(price=0), "invalid price"),
            ({"chart": {"result": [], "error": None}}, "no data"),
            ({}, "no data"),
        ]:
            with self.subTest(fragment=fragment), self.assertRaises(PriceError) as ctx:
                parse_chart_response("BBRI", payload)
            self.assertIn(fragment, str(ctx.exception))


class FetchTests(unittest.TestCase):
    def test_requests_jk_symbol_with_user_agent(self):
        with mock.patch.object(prices.urllib.request, "urlopen", return_value=respond(chart())) as urlopen:
            q = fetch_quote("bbri")
        request = urlopen.call_args.args[0]
        self.assertIn("/v8/finance/chart/BBRI.JK?", request.full_url)
        self.assertIn("Mozilla", request.get_header("User-agent"))
        self.assertEqual("BBRI", q.symbol)

    def test_falls_back_to_second_host_on_network_error(self):
        calls = [urllib.error.URLError("timed out"), respond(chart(price=4420.0))]
        with mock.patch.object(prices.urllib.request, "urlopen", side_effect=calls) as urlopen:
            q = fetch_quote("BBRI")
        self.assertEqual(2, urlopen.call_count)
        self.assertIn("query2", urlopen.call_args.args[0].full_url)
        self.assertEqual(Decimal("4420"), q.price)

    def test_unknown_symbol_reports_yahoo_reason(self):
        def not_found(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(json.dumps(NOT_FOUND).encode()))

        with mock.patch.object(prices.urllib.request, "urlopen", side_effect=not_found):
            with self.assertRaises(PriceError) as ctx:
                fetch_quote("ZZZZ")
        self.assertIn("delisted", str(ctx.exception))

    def test_fetch_quotes_splits_successes_and_failures(self):
        def fake(symbol):
            if symbol == "BAD":
                raise PriceError("BAD: no data returned")
            return prices.Quote(symbol, Decimal("100"), date(2026, 12, 2))

        with mock.patch.object(prices, "fetch_quote", side_effect=fake):
            quotes, errors = fetch_quotes(["bbri", "BBRI", "BAD"])
        self.assertEqual(["BBRI"], list(quotes))
        self.assertEqual({"BAD": "BAD: no data returned"}, errors)


if __name__ == "__main__":
    unittest.main()
