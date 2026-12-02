from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas.net_worth import FxRateRead, FxRefreshRead
from app.services import fx

router = APIRouter(prefix="/exchange-rates", tags=["exchange rates"])


@router.post("/refresh", response_model=FxRefreshRead)
def refresh_exchange_rates(
    force: bool = Query(default=False, description="Fetch even if rates were refreshed in the last 10 minutes."),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Fetch today's rate to IDR for every currency your accounts use (e.g. USD for PayPal).

    Uses Yahoo Finance (unofficial). If a fetch fails, the last saved rate keeps being used.
    """
    result = fx.refresh_rates(db, fx.currencies_in_use(db, user.id), force=force)
    db.commit()
    return FxRefreshRead(
        updated={c: FxRateRead(rate=q.price, as_of=q.as_of) for c, q in result.updated.items()},
        failed=result.failed,
        skipped=result.skipped,
        fetched_at=result.fetched_at,
    )
