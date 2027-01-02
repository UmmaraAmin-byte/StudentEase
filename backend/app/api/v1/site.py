from fastapi import APIRouter, Request

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import CheckoutOut, PaidIn, PaidOut, SiteOut
from app.config import get_settings
from app.platform import mail, safepay
from app.platform.rate_limit import limit
from app.services import payments

router = APIRouter(tags=["site"])


@router.get("/site")
def read_site() -> SiteOut:
    s = get_settings()
    return SiteOut(
        operator_name=s.operator_name,
        operator_contact=s.operator_contact,
        signups_open=s.signups_open,
        sends_email=mail.is_configured(),
        free_key=not s.gemini_paid,
        price_pkr=s.price_pkr,
        pass_days=s.pass_days,
        trial_days=s.trial_days,
        pays_online=safepay.is_configured(),
        test_payments=s.safepay_environment == "sandbox",
    )


@router.post("/me/pass", status_code=201)
def buy_pass(user: CurrentUser, db: Db) -> CheckoutOut:
    """Start a payment. The student pays on Safepay's own page."""
    limit("pay", str(user.id), 10)
    url, tracker = payments.begin(db, user)
    return CheckoutOut(url=url, tracker=tracker)


@router.post("/me/pass/check")
def check_pass(body: PaidIn, user: CurrentUser, db: Db) -> PaidOut:
    """Called while the student pays, and when they come back from Safepay."""
    limit("pay-check", str(user.id), 120)
    return PaidOut(paid=payments.check(db, user.id, body.tracker))


@router.post("/payments/safepay", status_code=204)
async def safepay_event(request: Request, db: Db) -> None:
    """Safepay tells us about a payment. Its signature is checked."""
    payments.receive(db, await request.body(), request.headers.get("x-sfpy-signature", ""))
