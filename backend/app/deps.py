"""FastAPI dependencies for the parts that talk to the outside world. Tests replace these
with fakes (see tests/conftest.py), so no test ever calls Claude or a real billing system."""

from fastapi import Depends
from sqlalchemy.orm import Session

from app.agent.triage import ClaudeTriager, OfflineTriager, Triager
from app.config import get_settings
from app.db import get_session
from app.integrations.billing import BillingClient, MockBilling


def get_triager() -> Triager:
    settings = get_settings()
    if settings.triage_mode == "claude":
        import anthropic

        return ClaudeTriager(
            anthropic.Anthropic(), model=settings.claude_model, effort=settings.claude_effort
        )
    return OfflineTriager()


def get_billing(session: Session = Depends(get_session)) -> BillingClient:
    return MockBilling(session)
