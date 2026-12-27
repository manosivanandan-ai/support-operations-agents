"""Helpdesk sync endpoints.

POST /helpdesk/sync pulls new tickets and runs them through the agent. It is called on a
schedule (see .github/workflows/helpdesk-sync.yml) and needs the X-Sync-Token header, so
visitors to the public demo can't trigger it. GET /helpdesk/status is public and shows
only whether a helpdesk is connected and how the last sync went.
"""

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.agent.triage import Triager
from app.config import get_settings
from app.db import get_session
from app.deps import get_billing, get_helpdesk, get_triager
from app.integrations.billing import BillingClient
from app.integrations.crm import MockCRM
from app.integrations.helpdesk import HelpdeskClient
from app.models import HelpdeskSyncState
from app.services.helpdesk_sync import sync_once

router = APIRouter(prefix="/helpdesk", tags=["helpdesk"])


@router.get("/status")
def helpdesk_status(
    session: Session = Depends(get_session),
    helpdesk: HelpdeskClient | None = Depends(get_helpdesk),
) -> dict[str, object]:
    if helpdesk is None:
        return {"connected": False, "provider": None, "last_run_at": None, "last_result": None}
    state = session.get(HelpdeskSyncState, helpdesk.provider)
    return {
        "connected": True,
        "provider": helpdesk.provider,
        "last_run_at": state.last_run_at if state else None,
        "last_result": (
            {k: v for k, v in state.last_result.items() if k != "errors"} if state else None
        ),
    }


@router.post("/sync")
def run_sync(
    x_sync_token: str = Header(default=""),
    session: Session = Depends(get_session),
    helpdesk: HelpdeskClient | None = Depends(get_helpdesk),
    triager: Triager = Depends(get_triager),
    billing: BillingClient = Depends(get_billing),
) -> dict[str, object]:
    settings = get_settings()
    expected = settings.helpdesk_sync_token
    if helpdesk is None or expected is None:
        raise HTTPException(status_code=404, detail="No helpdesk is connected.")
    if not hmac.compare_digest(x_sync_token, expected.get_secret_value()):
        raise HTTPException(status_code=401, detail="Wrong or missing X-Sync-Token.")
    report = sync_once(
        session,
        helpdesk,
        crm=MockCRM(session),
        triager=triager,
        billing=billing,
        limits=settings.policy_limits(),
        lookback_hours=settings.helpdesk_lookback_hours,
    )
    return report.as_dict()
