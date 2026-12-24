"""Application settings, read from environment variables (see .env.example)."""

from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.policy.risk import PolicyLimits


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://support_ops:support_ops@localhost:5432/support_ops"
    refund_auto_approve_limit_usd: Decimal = Decimal("250")
    pilot_mode: bool = True

    # "offline" uses keyword rules (no API key needed); "claude" calls Claude.
    triage_mode: str = "offline"
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "low"

    def policy_limits(self) -> "PolicyLimits":
        return PolicyLimits(
            refund_auto_approve_limit_usd=self.refund_auto_approve_limit_usd,
            pilot_mode=self.pilot_mode,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
