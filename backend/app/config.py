from functools import lru_cache
from pathlib import Path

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
    s3_access_key: str
    s3_secret_key: SecretStr
    file_link_minutes: int = 5
    max_file_bytes: int = 50 * 1024 * 1024
    max_batch_bytes: int = 500 * 1024 * 1024
    max_batch_files: int = 500
    max_zip_ratio: int = 100
    # Seconds that one file may take to read. It covers a long scanned book.
    extract_timeout: int = 1500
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
    # Other requests to the LLM by one student. A free key allows about 500 for the whole server.
    llm_requests_per_day: int = 100


@lru_cache
def get_settings() -> Settings:
    settings = Settings()  # type: ignore[call-arg]
    if len(settings.jwt_secret.get_secret_value()) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return settings
