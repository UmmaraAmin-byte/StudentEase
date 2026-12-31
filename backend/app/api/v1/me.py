from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import UserOut, UserPatch
from app.db.models import User

router = APIRouter(prefix="/me", tags=["profile"])


@router.get("", response_model=UserOut)
def read_me(user: CurrentUser) -> User:
    return user


@router.patch("", response_model=UserOut)
def update_me(body: UserPatch, user: CurrentUser, db: Db) -> User:
    for name, value in body.model_dump(exclude_unset=True).items():
        setattr(user, name, value)
    db.flush()
    return user
