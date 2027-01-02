import logging
from typing import Annotated

from fastapi import APIRouter, Cookie, Request, Response

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import EmailIn, LoginIn, PasswordIn, RegisterIn, ResetIn, TokenIn, TokenOut
from app.config import get_settings
from app.db.models import LinkPurpose, User
from app.errors import AppError
from app.platform import counters, mail
from app.platform.rate_limit import limit
from app.platform.security import check_password, create_access_token
from app.services import auth, email_links, samples
from app.workers import tasks

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("examready")
COOKIE = "examready_refresh"
COOKIE_PATH = "/api/v1/auth"
RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        path=settings.path_prefix + COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def start_session(db: Db, response: Response, user: User) -> TokenOut:
    db.flush()
    if samples.is_sample(db, user.id):
        # Their plans are not checked every hour, so it is done when somebody looks.
        try:
            tasks.check_plans.delay(str(user.id))
        except tasks.QUEUE_ERRORS:
            log.exception("The job queue is not reachable")
    _set_cookie(response, auth.issue_refresh_token(db, user.id))
    return TokenOut(access_token=create_access_token(user.id))


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Db) -> TokenOut:
    limit("register", _ip(request), get_settings().register_attempts_per_window)
    given = body.model_dump(exclude={"is_adult", "accepts_terms"})
    user = auth.register(db, **given)
    token = start_session(db, response, user)
    counters.add("signups")
    if mail.is_configured():
        db.commit()
        _send(user.email, LinkPurpose.confirm)
    return token


def _send(email: str, purpose: LinkPurpose) -> None:
    """The worker sends it, so the answer takes the same time for a known and an unknown email."""
    try:
        tasks.send_link.delay(email, purpose.value)
    except tasks.QUEUE_ERRORS:
        raise AppError(503, "try_later", "The email could not be sent. Try later.") from None


@router.post("/forgot", status_code=204)
def forgot_password(body: EmailIn, request: Request) -> None:
    """The answer is the same whether or not the account exists."""
    limit("forgot", _ip(request), 20)
    limit("forgot", body.email.lower(), 3)
    if not mail.is_configured():
        message = "This server cannot send email. Write to its operator for a new password."
        raise AppError(503, "no_email", message)
    _send(body.email.lower(), LinkPurpose.reset)


@router.post("/reset", status_code=204)
def reset_password(body: ResetIn, request: Request, db: Db) -> None:
    """Choose a new password with the link from the email. Ends every session."""
    limit("link", _ip(request), 30)
    user = email_links.use(db, body.token, LinkPurpose.reset)
    auth.set_password(db, user, body.password)


@router.post("/confirm", status_code=204)
def confirm_email(body: TokenIn, request: Request, db: Db) -> None:
    limit("link", _ip(request), 30)
    email_links.use(db, body.token, LinkPurpose.confirm)


@router.post("/confirm/send", status_code=204)
def send_confirmation(user: CurrentUser) -> None:
    limit("confirm", str(user.id), 3)
    if mail.is_configured() and not user.email_confirmed_at:
        _send(user.email, LinkPurpose.confirm)


@router.post("/password")
def change_password(body: PasswordIn, user: CurrentUser, response: Response, db: Db) -> TokenOut:
    """Ends every other session."""
    limit("password", str(user.id), 10)
    if not check_password(body.current, user.password_hash):
        message = "This password is not correct"
        raise AppError(422, "wrong_password", message, {"current": message})
    auth.set_password(db, user, body.new)
    return start_session(db, response, user)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Db) -> TokenOut:
    allowed = get_settings().login_attempts_per_window
    limit("login", f"{_ip(request)}|{body.email.lower()}", allowed)
    return start_session(db, response, auth.log_in(db, **body.model_dump()))


@router.post("/refresh")
def refresh(response: Response, db: Db, token: RefreshCookie = None) -> TokenOut:
    rotated = auth.rotate(db, token) if token else None
    if rotated is None:
        # Save a possible session shutdown before the error below rolls back.
        db.commit()
        raise AppError(401, "login_required", "Please log in")
    user_id, new_token = rotated
    _set_cookie(response, new_token)
    return TokenOut(access_token=create_access_token(user_id))


@router.post("/logout", status_code=204)
def logout(response: Response, db: Db, token: RefreshCookie = None) -> None:
    if token:
        auth.log_out(db, token)
    response.delete_cookie(COOKIE, path=get_settings().path_prefix + COOKIE_PATH)
