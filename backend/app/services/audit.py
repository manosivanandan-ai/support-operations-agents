"""Audit log: an append-only record of everything the system does for a request."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent


def record_event(
    session: Session,
    *,
    event_type: str,
    actor: str,
    request_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    """Add an audit event to the current transaction. It is saved when the caller
    commits, together with the change it describes, so the log can't drift from the data."""
    event = AuditEvent(
        request_id=request_id, event_type=event_type, actor=actor, payload=payload or {}
    )
    session.add(event)
    return event


def events_for_request(session: Session, request_id: uuid.UUID) -> list[AuditEvent]:
    stmt = select(AuditEvent).where(AuditEvent.request_id == request_id).order_by(AuditEvent.id)
    return list(session.scalars(stmt))
