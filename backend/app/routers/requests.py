"""Support requests: receive them, link them to a CRM account, and expose their audit trail."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_session
from app.integrations.crm import MockCRM
from app.models import SupportRequest
from app.schemas import (
    AccountOut,
    AuditEventOut,
    SupportRequestCreated,
    SupportRequestIn,
    SupportRequestOut,
)
from app.services.audit import events_for_request, record_event

router = APIRouter(prefix="/requests", tags=["requests"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SupportRequestCreated)
def create_request(
    payload: SupportRequestIn, session: Session = Depends(get_session)
) -> SupportRequestCreated:
    """Store a new request and look up who sent it.

    v0.1 stops here. From v0.2 this also triggers triage: classify, retrieve evidence,
    propose an action and a draft reply (see ARCHITECTURE.md, "Request lifecycle").
    """
    email = payload.customer_email.lower()
    support_request = SupportRequest(
        channel=payload.channel,
        customer_email=email,
        subject=payload.subject,
        body=payload.body,
    )
    session.add(support_request)
    session.flush()  # assigns the id so audit events can reference it

    record_event(
        session,
        request_id=support_request.id,
        event_type="request.received",
        actor="system",
        payload={"channel": payload.channel, "subject": payload.subject},
    )

    account = MockCRM(session).find_account_by_email(email)
    support_request.account_id = account.id if account else None
    record_event(
        session,
        request_id=support_request.id,
        event_type="crm.lookup",
        actor="system",
        payload={"found": account is not None, "account_id": account.id if account else None},
    )

    session.commit()
    return SupportRequestCreated(
        request=SupportRequestOut.model_validate(support_request),
        account=AccountOut.model_validate(account) if account else None,
    )


@router.get("/{request_id}", response_model=SupportRequestOut)
def get_request(request_id: uuid.UUID, session: Session = Depends(get_session)) -> SupportRequest:
    support_request = session.get(SupportRequest, request_id)
    if support_request is None:
        raise HTTPException(status_code=404, detail="Support request not found")
    return support_request


@router.get("/{request_id}/audit", response_model=list[AuditEventOut])
def get_request_audit(
    request_id: uuid.UUID, session: Session = Depends(get_session)
) -> list[AuditEventOut]:
    if session.get(SupportRequest, request_id) is None:
        raise HTTPException(status_code=404, detail="Support request not found")
    return [AuditEventOut.model_validate(e) for e in events_for_request(session, request_id)]
