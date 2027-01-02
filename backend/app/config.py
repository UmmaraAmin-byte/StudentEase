from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str
    # Signs access tokens. There is no default, so a deployment cannot start with a known key.
    jwt_secret: SecretStr
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    cookie_secure: bool = True
    login_attempts_per_window: int = 10
    register_attempts_per_window: int = 20
    rate_window_seconds: int = 900

    s3_endpoint: str
    s3_bucket: str = "examready"
    s3_region: str = "us-east-1"
    s3_access_key: str
    s3_secret_key: SecretStr
    file_link_minutes: int = 5
    max_file_bytes: int = 50 * 1024 * 1024
    max_batch_bytes: int = 500 * 1024 * 1024
    max_batch_files: int = 500
    max_zip_ratio: int = 100
    # Seconds that one file may take to read. It covers a long scanned book.
    extract_timeout: int = 1500
    # Address space that reading one file may use. Above it, only that file fails.
    extract_memory_mb: int = 8192
    # Seconds between the jobs that look for stuck files and open payments. A database that is paid
    # by the hour, or free for some hours, can only sleep in between.
    housekeeping_seconds: int = 120
    # The address students use, for links in emails and the way back from a payment.
    public_url: str = "http://localhost:8080"
    # What the host puts in front of every address, such as "/~/+" on Streamlit Community Cloud.
    path_prefix: str = ""
    # Shown in the terms and the privacy page. The law asks for a real name and address.
    operator_name: str = ""
    operator_contact: str = ""
    signups_open: bool = True

    # Any SMTP account. Without one, emails cannot be confirmed and a password is reset with
    # `python -m app.admin reset-link EMAIL`.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_encrypted: bool = True
    mail_from: str = ""
    # Gets a message when something on the server needs a person.
    alert_email: str = ""

    # 0 means that the app is free for everyone. Otherwise the price of one pass in rupees.
    price_pkr: int = 0
    pass_days: int = 30
    trial_days: int = 7
    # From the Safepay dashboard. Without them an administrator adds the days by hand.
    safepay_environment: Literal["sandbox", "production"] = "sandbox"
    safepay_api_key: str = ""
    safepay_secret_key: SecretStr = SecretStr("")
    # Needed with real money. In the sandbox, the app can go without it and ask Safepay itself.
    safepay_webhook_secret: SecretStr = SecretStr("")
    # The browser tests put a stand-in here, so they need no account. Only for the sandbox.
    safepay_url: str = ""

    models_dir: Path = Path("models")
    # Leave empty to turn virus scanning off, for example on a laptop.
    clamav_host: str = ""

    # The prediction service. Only this backend can reach it.
    ml_url: str = "http://127.0.0.1:8100"

    # Leave empty to turn off handwriting reading. With a free key, Google may use what is sent
    # and people there may read it. The student is told this before they allow it.
    gemini_api_key: SecretStr = SecretStr("")
    # The browser tests put a stand-in here, so they need no key.
    gemini_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-3.5-flash-lite"
    handwriting_pages_per_day: int = 100
    # Set to true only if billing is on for the key's project. Google then does not use what is
    # sent to improve its products, and students are told so.
    gemini_paid: bool = False
    # What the key allows for all students together. 0 means no limit of our own.
    gemini_requests_per_day: int = 480
    gemini_requests_per_minute: int = 14
    # Requests by one student. When half of the day's requests are used, the fair share applies.
    llm_requests_per_day: int = 100
    llm_fair_share: int = 20


@lru_cache
def get_settings() -> Settings:
    settings = Settings()  # type: ignore[call-arg]
    if len(settings.jwt_secret.get_secret_value()) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    if settings.safepay_api_key:
        real = settings.safepay_environment == "production"
        if not settings.safepay_secret_key.get_secret_value():
            raise RuntimeError("Safepay needs its API key and its secret key")
        if real and not settings.safepay_webhook_secret.get_secret_value():
            raise RuntimeError("Safepay needs its webhook secret before it takes real money")
        if real and settings.safepay_url:
            raise RuntimeError("SAFEPAY_URL is only for tests in the sandbox")
    return settings
