import logging
import uuid

from fastapi import APIRouter
from sqlalchemy import func, or_, select

from app.api.deps import Admin, Db, Limit, Offset
from app.api.v1.schemas import AccountOut, AccountPatch, AccountsOut, OverviewOut
from app.db.models import Role, SampleStudent, User
from app.errors import AppError, NotFound
from app.services import access, auth, operations, samples

router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger("examready")


def _out(user: User, sample: bool) -> AccountOut:
    return AccountOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        created_at=user.created_at,
        email_confirmed_at=user.email_confirmed_at,
        access_until=access.until(user),
        closed_at=user.closed_at,
        role=user.role,
        sample=sample,
    )


@router.get("/overview", response_model=OverviewOut)
def read_overview(_: Admin, db: Db) -> dict[str, object]:
    return operations.overview(db)


@router.get("/accounts")
def read_accounts(
    _: Admin, db: Db, q: str = "", limit: Limit = 20, offset: Offset = 0
) -> AccountsOut:
    """Names and emails only. An administrator cannot open a student's courses or documents."""
    found = select(User)
    if q.strip():
        word = q.strip()
        found = found.where(
            or_(
                User.email.icontains(word, autoescape=True),
                User.full_name.icontains(word, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(found.subquery())) or 0
    rows = db.scalars(
        found.order_by(User.created_at.desc(), User.id).limit(limit).offset(offset)
    ).all()
    invented = set(
        db.scalars(
            select(SampleStudent.student_id).where(
                SampleStudent.student_id.in_([u.id for u in rows])
            )
        )
    )
    return AccountsOut(items=[_out(u, u.id in invented) for u in rows], total=total)


@router.patch("/accounts/{account_id}")
def change_account(account_id: uuid.UUID, body: AccountPatch, admin: Admin, db: Db) -> AccountOut:
    """Close or open an account, or add days that were paid in another way."""
    user = db.scalar(select(User).where(User.id == account_id).with_for_update())
    if user is None:
        raise NotFound("Account")
    if body.closed is not None:
        if user.role == Role.admin:
            raise AppError(409, "is_admin", "An administrator cannot be closed here")
        user.closed_at = func.now() if body.closed else None  # type: ignore[assignment]
        if body.closed:
            auth.end_sessions(db, user.id)
    if body.add_days:
        access.add_days(user, body.add_days)
    db.flush()
    db.refresh(user)
    changed = body.model_dump(exclude_unset=True)
    log.warning("Admin %s changed account %s: %s", admin.id, user.id, changed)
    return _out(user, samples.is_sample(db, user.id))
