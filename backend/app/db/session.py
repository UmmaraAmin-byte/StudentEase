import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """One transaction per request. It is saved only if the request succeeds."""
    with sessionmaker(get_engine(), expire_on_commit=False).begin() as db:
        yield db


def act_as(db: Session, user_id: uuid.UUID) -> None:
    """Tell PostgreSQL who is asking, for row-level security. Ends with the transaction."""
    db.execute(text("SELECT set_config('app.user_id', :id, true)"), {"id": str(user_id)})
