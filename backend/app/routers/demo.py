"""Demo helpers. Only active when DEMO_MODE=true, which the hosted public demo sets."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.models import (
    Approval,
    AuditEvent,
    HelpdeskLink,
    MockRefund,
    SupportRequest,
    TriageRecord,
)

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post("/reset")
def reset_demo(session: Session = Depends(get_session)) -> dict[str, str]:
    """Delete every request and everything linked to it. Seed data (CRM, articles) stays."""
    if not get_settings().demo_mode:
        raise HTTPException(status_code=404, detail="Not found")
    for model in (AuditEvent, Approval, TriageRecord, MockRefund, HelpdeskLink, SupportRequest):
        session.execute(delete(model))
    session.commit()
    return {"status": "reset"}


@router.get("")
def demo_status() -> dict[str, bool]:
    """Tells the console whether to show the 'clear the demo' button."""
    return {"demo_mode": get_settings().demo_mode}
