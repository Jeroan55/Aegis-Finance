from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas.net_worth import NetWorthHistoryRead, NetWorthRead
from app.services import net_worth as service

router = APIRouter(prefix="/net-worth", tags=["net worth"])


@router.get("", response_model=NetWorthRead)
def get_net_worth(
    as_of: date | None = Query(default=None, description="Defaults to today."),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Total net worth, with a breakdown by account and by bank or platform."""
    summary = service.get_net_worth(db, user.id, as_of or date.today())
    return NetWorthRead.model_validate(asdict(summary))


@router.get("/history", response_model=NetWorthHistoryRead)
def get_net_worth_history(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Net worth on each date a balance changed, for charting over time."""
    if start is not None and end is not None and start > end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="start must be on or before end.",
        )
    points = service.get_net_worth_history(db, user.id, start, end)
    return NetWorthHistoryRead(
        currency=service.BASE_CURRENCY,
        points=[asdict(p) for p in points],
    )
