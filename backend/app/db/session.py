import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.config import get_settings

# As many as the threads that answer requests. PostgreSQL allows 100 in all.
CONNECTIONS = 40


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=CONNECTIONS - 5)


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
