"""Application settings, read from environment variables (see .env.example)."""

from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://support_ops:support_ops@localhost:5432/support_ops"
    refund_auto_approve_limit_usd: Decimal = Decimal("250")
    pilot_mode: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
