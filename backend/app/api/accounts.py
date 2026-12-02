import uuid
from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import FinancialAccount, User
from app.schemas.net_worth import AccountWithLatestBalance, SnapshotCreate, SnapshotRead
from app.services import net_worth as service

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountWithLatestBalance])
def list_accounts(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """All of your accounts, with each one's most recent recorded balance."""
    accounts = service.load_accounts(db, user.id)
    latest = {
        s.account_id: s
        for s in service.load_latest_snapshots(db, [a.id for a in accounts], date.today())
    }
    result = []
    for account in sorted(accounts, key=lambda a: (a.source_name, a.name)):
        snap = latest.get(account.id)
        result.append(
            AccountWithLatestBalance(
                **asdict(account),
                latest_balance=snap.balance if snap else None,
                latest_balance_date=snap.as_of_date if snap else None,
            )
        )
    return result


@router.post("/{account_id}/snapshots", response_model=SnapshotRead)
def record_balance(
    account_id: uuid.UUID,
    payload: SnapshotCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Record an account's balance for a date. Recording the same date again replaces it."""
    account = db.scalar(
        select(FinancialAccount).where(
            FinancialAccount.id == account_id,
            FinancialAccount.user_id == user.id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")

    as_of_date = payload.as_of_date or date.today()
    if as_of_date > date.today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="as_of_date cannot be in the future.",
        )

    snapshot = service.record_snapshot(db, account, as_of_date, payload.balance, payload.note)
    db.commit()
    db.refresh(snapshot)
    return snapshot
