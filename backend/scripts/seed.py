"""Create your user, financial sources and accounts.

Usage (from the backend/ directory, with the venv active):

    python -m scripts.seed --email you@example.com --name "Your Name"

Safe to run repeatedly: anything that already exists is left as it is. To add
another bank or platform, add a line to ACCOUNTS below and run it again.
"""

import argparse

from sqlalchemy import select

from app.database.session import SessionLocal
from app.models import FinancialAccount, FinancialSource, User
from app.models.enums import FinancialAccountType, FinancialSourceType

# (source name, source type, account name, account type, currency)
ACCOUNTS = [
    ("BCA", FinancialSourceType.BANK, "BCA Tahapan", FinancialAccountType.SAVINGS, "IDR"),
    ("Stockbit", FinancialSourceType.INVESTMENT_PLATFORM, "Stockbit", FinancialAccountType.BROKERAGE, "IDR"),
    ("Jenius", FinancialSourceType.BANK, "Jenius", FinancialAccountType.SAVINGS, "IDR"),
    ("Krom", FinancialSourceType.BANK, "Krom", FinancialAccountType.SAVINGS, "IDR"),
    ("DANA", FinancialSourceType.E_WALLET, "DANA", FinancialAccountType.E_WALLET, "IDR"),
    # PayPal balances are entered in USD and converted to IDR at the daily rate.
    ("PayPal", FinancialSourceType.E_WALLET, "PayPal", FinancialAccountType.E_WALLET, "USD"),
    # More examples:
    # ("Mandiri", FinancialSourceType.BANK, "Mandiri Tabungan", FinancialAccountType.SAVINGS, "IDR"),
    # ("GoPay", FinancialSourceType.E_WALLET, "GoPay", FinancialAccountType.E_WALLET, "IDR"),
]

# Authentication is not implemented yet. "!" can never match a real password
# hash, so this account cannot be logged into until a password is set.
UNUSABLE_PASSWORD = "!"


def seed(email: str, full_name: str | None) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, full_name=full_name, password_hash=UNUSABLE_PASSWORD)
            db.add(user)
            db.flush()
            print(f"Created user {email}")
        else:
            print(f"User {email} already exists")

        for source_name, source_type, account_name, account_type, currency in ACCOUNTS:
            source = db.scalar(
                select(FinancialSource).where(
                    FinancialSource.user_id == user.id,
                    FinancialSource.name == source_name,
                )
            )
            if source is None:
                source = FinancialSource(user=user, name=source_name, source_type=source_type)
                db.add(source)
                db.flush()
                print(f"Created source {source_name}")

            account = db.scalar(
                select(FinancialAccount).where(
                    FinancialAccount.financial_source_id == source.id,
                    FinancialAccount.name == account_name,
                )
            )
            if account is None:
                account = FinancialAccount(
                    user=user,
                    financial_source=source,
                    name=account_name,
                    account_type=account_type,
                    currency=currency,
                )
                db.add(account)
                db.flush()
                print(f"Created account {account_name}")

        db.commit()

        print("\nYour accounts:")
        for account in db.scalars(
            select(FinancialAccount)
            .where(FinancialAccount.user_id == user.id)
            .order_by(FinancialAccount.name)
        ):
            print(f"  {account.id}  {account.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create your user, sources and accounts.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default=None, help="Your full name (optional)")
    args = parser.parse_args()
    seed(args.email.strip().lower(), args.name)


if __name__ == "__main__":
    main()
