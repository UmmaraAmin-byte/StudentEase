from collections.abc import AsyncIterator, Iterator
from typing import Annotated

from anyio import CapacityLimiter
from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.models import Role, User
from app.db.session import CONNECTIONS, act_as, get_db
from app.errors import AppError, NotFound
from app.platform.security import read_access_token
from app.services.auth import CLOSED

_turns = CapacityLimiter(CONNECTIONS)


async def _turn() -> AsyncIterator[None]:
    """Further requests wait here, before they use a thread or a connection.

    Otherwise, in a crowd, some would hold all connections and the others all threads, and
    neither could finish.
    """
    me = object()
    await _turns.acquire_on_behalf_of(me)
    try:
        yield
    finally:
        _turns.release_on_behalf_of(me)


def open_db(_: Annotated[None, Depends(_turn, scope="function")]) -> Iterator[Session]:
    yield from get_db()


# "function" scope saves the transaction before the response is sent, not after it.
Db = Annotated[Session, Depends(open_db, scope="function")]
_bearer = HTTPBearer(auto_error=False)


def current_user(
    db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    user_id = read_access_token(credentials.credentials) if credentials else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise AppError(401, "login_required", "Please log in")
    if user.closed_at:
        raise AppError(403, "account_closed", CLOSED)
    act_as(db, user.id)
    return user


def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != Role.admin:
        # The same answer as for an address that does not exist.
        raise NotFound("Page")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
Admin = Annotated[User, Depends(admin_user)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]
