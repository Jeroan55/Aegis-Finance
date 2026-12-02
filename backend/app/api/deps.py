from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User


def get_current_user(db: Session = Depends(get_db)) -> User:
    """Temporary single-user stand-in for authentication.

    Returns the only active user in the database. Endpoints depend on this
    function, so replacing it with real authentication later needs no changes
    to the endpoints themselves.
    """
    users = db.scalars(select(User).where(User.is_active.is_(True)).limit(2)).all()
    if not users:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No user set up yet. Run: python -m scripts.seed --email you@example.com",
        )
    if len(users) > 1:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="More than one active user exists, but authentication is not implemented yet.",
        )
    return users[0]
