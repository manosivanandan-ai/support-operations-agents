"""Application settings, read from environment variables (see .env.example)."""

from decimal import Decimal
from functools import lru_cache

from pydantic import SecretStr, field_validator, model_validator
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

    # Public demo only: allows POST /demo/reset to clear all requests.
    demo_mode: bool = False

    # Real helpdesk. "none" keeps the app to its own inbox; "hubspot" pulls HubSpot tickets.
    helpdesk: str = "none"
    hubspot_token: SecretStr | None = None
    hubspot_portal_id: str | None = None  # only used to link back to tickets
    hubspot_base_url: str = "https://api.hubapi.com"
    # Whoever calls POST /helpdesk/sync must send this in the X-Sync-Token header.
    helpdesk_sync_token: SecretStr | None = None
    # On the very first sync, look this far back for tickets.
    helpdesk_lookback_hours: int = 24

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, url: str) -> str:
        """Hosted databases (Neon, Render, Railway) hand out postgres:// URLs. SQLAlchemy
        needs to be told which driver to use, so rewrite them to postgresql+psycopg://."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @model_validator(mode="after")
    def demo_needs_a_real_database(self) -> "Settings":
        """In a hosted demo, a missing DATABASE_URL means the default (localhost) would be used.
        Stop at start-up with a clear message instead of failing later on a refused connection."""
        if self.demo_mode and "database_url" not in self.model_fields_set:
            raise ValueError(
                "DEMO_MODE is on but DATABASE_URL is not set, so the app would try a database "
                "on localhost. Set DATABASE_URL to the hosted database's connection string."
            )
        return self

    @model_validator(mode="after")
    def check_helpdesk(self) -> "Settings":
        if self.helpdesk not in ("none", "hubspot"):
            raise ValueError("HELPDESK must be 'none' or 'hubspot'.")
        if self.helpdesk == "hubspot" and self.hubspot_token is None:
            raise ValueError(
                "HELPDESK is 'hubspot' but HUBSPOT_TOKEN is not set. "
                "See docs/HUBSPOT_SETUP.md for how to create a HubSpot service key."
            )
        return self

    def policy_limits(self) -> "PolicyLimits":
        return PolicyLimits(
            refund_auto_approve_limit_usd=self.refund_auto_approve_limit_usd,
            pilot_mode=self.pilot_mode,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
