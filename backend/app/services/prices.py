"""Latest stock prices for IDX tickers from Yahoo Finance.

This uses Yahoo's public chart endpoint (no API key). It is unofficial: Yahoo
can change or block it without notice, and prices are usually delayed by
about 15 minutes. Callers must treat every fetch as fallible and keep the
last saved price when one fails.

IDX tickers are queried with Yahoo's ".JK" suffix (BBRI -> BBRI.JK).
Exchange rates use Yahoo's currency-pair symbols (USD->IDR is "USDIDR=X").
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

SOURCE_NAME = "Yahoo Finance"
EXCHANGE_SUFFIX = ".JK"
EXPECTED_CURRENCY = "IDR"
# WIB is UTC+7 all year (no daylight saving). A fixed offset avoids needing
# the tzdata package, which Windows Python does not include by default.
JAKARTA = timezone(timedelta(hours=7), "WIB")
TIMEOUT_SECONDS = 8
_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
_HEADERS = {
    # Yahoo rejects requests without a browser-like user agent.
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AegisFinance/0.1",
    "Accept": "application/json",
}


class PriceError(Exception):
    """A price could not be fetched or understood."""


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: Decimal
    as_of: date


def parse_chart_response(symbol: str, payload: dict, expected_currency: str = EXPECTED_CURRENCY) -> Quote:
    """Extract the latest price from a Yahoo chart response. Raises PriceError."""
    chart = payload.get("chart") or {}
    error = chart.get("error")
    if error:
        raise PriceError(f"{symbol}: {error.get('description') or error.get('code') or 'unknown error'}")
    results = chart.get("result") or []
    if not results:
        raise PriceError(f"{symbol}: no data returned")
    meta = results[0].get("meta") or {}

    currency = meta.get("currency")
    if currency != expected_currency:
        raise PriceError(f"{symbol}: unexpected currency {currency!r}")

    raw_price = meta.get("regularMarketPrice")
    if raw_price is None:
        raise PriceError(f"{symbol}: no price in response")
    try:
        # Go through str() so 4410.0 becomes Decimal("4410.0"), not a binary-float expansion.
        price = Decimal(str(raw_price))
    except InvalidOperation as exc:
        raise PriceError(f"{symbol}: invalid price {raw_price!r}") from exc
    if not price.is_finite() or price <= 0:
        raise PriceError(f"{symbol}: invalid price {raw_price!r}")

    timestamp = meta.get("regularMarketTime")
    if not isinstance(timestamp, (int, float)):
        raise PriceError(f"{symbol}: no price time in response")
    as_of = datetime.fromtimestamp(timestamp, tz=JAKARTA).date()

    if price == price.to_integral_value():
        price = price.quantize(Decimal(1))  # 4410.0 -> 4410
    return Quote(symbol=symbol, price=price, as_of=as_of)


def _fetch_chart(yahoo_symbol: str, label: str, expected_currency: str) -> Quote:
    """Fetch the latest value for a Yahoo symbol. Raises PriceError on any failure."""
    quoted = urllib.parse.quote(yahoo_symbol)
    last_error: Exception | None = None
    for host in _HOSTS:
        url = f"https://{host}/v8/finance/chart/{quoted}?range=1d&interval=1d"
        request = urllib.request.Request(url, headers=_HEADERS)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                payload = json.load(response)
            return parse_chart_response(label, payload, expected_currency)
        except urllib.error.HTTPError as exc:
            # 404 carries a JSON body explaining an unknown symbol; surface it.
            try:
                return parse_chart_response(label, json.load(exc), expected_currency)
            except PriceError as parsed:
                last_error = parsed
            except Exception:
                last_error = PriceError(f"{label}: HTTP {exc.code} from {host}")
        except PriceError:
            raise  # a valid response that says the symbol has no usable price
        except Exception as exc:  # network errors, timeouts, bad JSON
            last_error = PriceError(f"{label}: {exc}")
    raise last_error or PriceError(f"{label}: unknown error")


def fetch_quote(symbol: str) -> Quote:
    """Fetch one IDX ticker's latest price in IDR. Raises PriceError on any failure."""
    symbol = symbol.upper()
    return _fetch_chart(symbol + EXCHANGE_SUFFIX, symbol, EXPECTED_CURRENCY)


def fetch_fx_rate(base: str, quote: str = EXPECTED_CURRENCY) -> Quote:
    """Fetch how many `quote` units one `base` unit buys (e.g. USD -> IDR). Raises PriceError."""
    base, quote = base.upper(), quote.upper()
    return _fetch_chart(f"{base}{quote}=X", f"{base}/{quote}", quote)


def fetch_quotes(symbols: list[str]) -> tuple[dict[str, Quote], dict[str, str]]:
    """Fetch several tickers concurrently. Returns (quotes by symbol, error message by symbol)."""
    unique = sorted({s.upper() for s in symbols})
    quotes: dict[str, Quote] = {}
    errors: dict[str, str] = {}
    if not unique:
        return quotes, errors

    def one(symbol: str):
        try:
            return symbol, fetch_quote(symbol), None
        except PriceError as exc:
            return symbol, None, str(exc)

    with ThreadPoolExecutor(max_workers=min(8, len(unique))) as pool:
        for symbol, quote, error in pool.map(one, unique):
            if quote is not None:
                quotes[symbol] = quote
            else:
                errors[symbol] = error
    return quotes, errors
