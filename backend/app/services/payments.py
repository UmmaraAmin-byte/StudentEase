"""Buying a pass. A pass is paid once and never renews by itself."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Payment, PaymentStatus, User
from app.errors import AppError, NotFound
from app.platform import safepay
from app.services import access

log = logging.getLogger("examready")


def _busy() -> AppError:
    return AppError(503, "payment_unavailable", "The payment service does not answer. Try later.")


def begin(db: Session, user: User) -> tuple[str, str]:
    """The address where the student pays, and Safepay's name for the payment."""
    settings = get_settings()
    if not settings.price_pkr or not safepay.is_configured():
        raise AppError(503, "payment_not_set_up", "Online payment is not set up on this server")
    order = uuid.uuid4()
    amount = settings.price_pkr * 100
    site = settings.public_url.rstrip("/")
    try:
        tracker = safepay.start(amount, str(order))
        address = safepay.page(tracker, f"{site}/pass", f"{site}/pass?cancelled=1")
    except safepay.PaymentUnavailable as error:
        log.warning("A payment could not be started: %s", error)
        raise _busy() from None
    db.add(
        Payment(
            id=order,
            user_id=user.id,
            tracker=tracker,
            amount=amount,
            days=settings.pass_days,
            environment=settings.safepay_environment,
            status=PaymentStatus.started,
        )
    )
    return address, tracker


def check(db: Session, user_id: uuid.UUID, tracker: str) -> bool:
    """Asks Safepay, because the address the student comes back with proves nothing."""
    payment = db.scalar(
        select(Payment).where(Payment.tracker == tracker, Payment.user_id == user_id)
    )
    if payment is None:
        raise NotFound("Payment")
    if payment.status == PaymentStatus.paid:
        return True
    try:
        if not safepay.is_paid(tracker):
            return False
    except safepay.PaymentUnavailable as error:
        log.warning("A payment could not be checked: %s", error)
        raise _busy() from None
    settle(db, tracker)
    return True


def settle(db: Session, tracker: str) -> None:
    """Safepay may report a payment many times. The days are added once."""
    payment = db.scalar(select(Payment).where(Payment.tracker == tracker).with_for_update())
    if payment is None or payment.status == PaymentStatus.paid:
        return
    payment.status, payment.paid_at = PaymentStatus.paid, datetime.now(UTC)
    if payment.user_id:
        user = db.scalars(select(User).where(User.id == payment.user_id).with_for_update()).one()
        access.add_days(user, payment.days)
    db.flush()


def receive(db: Session, body: bytes, signature: str) -> None:
    event = safepay.read_event(body, signature)
    if event is None:
        raise AppError(401, "bad_signature", "This message was not signed by Safepay")
    data = event.get("data")
    if event.get("type") != "payment.succeeded" or not isinstance(data, dict):
        return
    payment = db.scalar(select(Payment).where(Payment.tracker == str(data.get("tracker"))))
    if payment is None or data.get("state") != safepay.PAID:
        return
    if (data.get("amount"), data.get("currency")) != (payment.amount, "PKR"):
        log.error("A payment has another amount than its order, payment=%s", payment.id)
        return
    settle(db, payment.tracker)


def check_open(db: Session) -> None:
    """Finds payments whose message never arrived."""
    if not safepay.is_configured():
        return
    now = datetime.now(UTC)
    waiting = db.scalars(
        select(Payment.tracker).where(
            Payment.status == PaymentStatus.started,
            Payment.environment == get_settings().safepay_environment,
            Payment.created_at > now - timedelta(days=1),
            Payment.created_at < now - timedelta(minutes=10),
        )
    ).all()
    for tracker in waiting:
        try:
            if safepay.is_paid(tracker):
                settle(db, tracker)
                db.commit()
        except safepay.PaymentUnavailable as error:
            log.warning("A payment could not be checked: %s", error)
            return
