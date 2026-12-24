"""Support requests: receive and process them, and show their status and audit trail."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.orchestrator import process_request
from app.agent.triage import Triager
from app.config import get_settings
from app.db import get_session
from app.deps import get_billing, get_triager
from app.integrations.billing import BillingClient
from app.integrations.crm import MockCRM
from app.models import Account, Approval, SupportRequest, TriageRecord
from app.schemas import (
    AccountOut,
    ApprovalOut,
    AuditEventOut,
    SupportRequestDetail,
    SupportRequestIn,
    SupportRequestOut,
    TriageOut,
)
from app.services.audit import events_for_request, record_event

router = APIRouter(prefix="/requests", tags=["requests"])


def _detail(session: Session, sr: SupportRequest) -> SupportRequestDetail:
    account = session.get(Account, sr.account_id) if sr.account_id else None
    triage = session.scalars(select(TriageRecord).where(TriageRecord.request_id == sr.id)).first()
    approvals = session.scalars(
        select(Approval).where(Approval.request_id == sr.id).order_by(Approval.id)
    ).all()
    return SupportRequestDetail(
        request=SupportRequestOut.model_validate(sr),
        account=AccountOut.model_validate(account) if account else None,
        triage=TriageOut.model_validate(triage) if triage else None,
        approvals=[ApprovalOut.model_validate(a) for a in approvals],
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SupportRequestDetail)
def create_request(
    payload: SupportRequestIn,
    session: Session = Depends(get_session),
    triager: Triager = Depends(get_triager),
    billing: BillingClient = Depends(get_billing),
) -> SupportRequestDetail:
    """Store a new request, then run it through the orchestrator (see ARCHITECTURE.md)."""
    sr = SupportRequest(
        channel=payload.channel,
        customer_email=payload.customer_email.lower(),
        subject=payload.subject,
        body=payload.body,
    )
    session.add(sr)
    session.flush()  # assigns the id so audit events can reference it
    record_event(
        session,
        request_id=sr.id,
        event_type="request.received",
        actor="system",
        payload={"channel": payload.channel, "subject": payload.subject},
    )
    process_request(
        session,
        sr,
        crm=MockCRM(session),
        triager=triager,
        billing=billing,
        limits=get_settings().policy_limits(),
    )
    session.commit()
    return _detail(session, sr)


@router.get("/{request_id}", response_model=SupportRequestDetail)
def get_request(
    request_id: uuid.UUID, session: Session = Depends(get_session)
) -> SupportRequestDetail:
    sr = session.get(SupportRequest, request_id)
    if sr is None:
        raise HTTPException(status_code=404, detail="Support request not found")
    return _detail(session, sr)


@router.get("/{request_id}/audit", response_model=list[AuditEventOut])
def get_request_audit(
    request_id: uuid.UUID, session: Session = Depends(get_session)
) -> list[AuditEventOut]:
    if session.get(SupportRequest, request_id) is None:
        raise HTTPException(status_code=404, detail="Support request not found")
    return [AuditEventOut.model_validate(e) for e in events_for_request(session, request_id)]
