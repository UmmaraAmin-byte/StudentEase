from functools import lru_cache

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


@lru_cache
def get_settings() -> Settings:
    settings = Settings()  # type: ignore[call-arg]
    if len(settings.jwt_secret.get_secret_value()) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return settings
