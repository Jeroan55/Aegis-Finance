"""Check that live prices can be fetched from Yahoo Finance.

Usage (from the backend/ directory, with the venv active):

    python -m scripts.check_prices BBRI BMRI TLKM

Prints each ticker's latest price, or the reason it couldn't be fetched.
Nothing is saved to the database.
"""

import sys

from app.services.prices import SOURCE_NAME, fetch_quotes


def main() -> int:
    symbols = sys.argv[1:] or ["BBRI", "BMRI", "TLKM"]
    print(f"Fetching {', '.join(s.upper() for s in symbols)} from {SOURCE_NAME}...")
    quotes, errors = fetch_quotes(symbols)
    for symbol, quote in sorted(quotes.items()):
        print(f"  OK    {symbol:<6} Rp {quote.price:>10,}  (as of {quote.as_of:%d %b %Y})".replace(",", "."))
    for symbol, error in sorted(errors.items()):
        print(f"  FAIL  {symbol:<6} {error}")
    return 0 if quotes and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
