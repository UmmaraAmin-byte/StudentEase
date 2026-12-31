import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """One transaction per request. It is saved only if the request succeeds.

    Code that starts a background job saves earlier, so the job can see its row.
    """
    with Session(get_engine(), expire_on_commit=False) as db:
        yield db
        db.commit()


def act_as(db: Session, user_id: uuid.UUID) -> None:
    """Tell PostgreSQL who is asking, for row-level security. Ends with the transaction."""
    db.execute(text("SELECT set_config('app.user_id', :id, true)"), {"id": str(user_id)})
