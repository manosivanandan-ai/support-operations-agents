"""Helpdesk sync: pull new tickets, run each through the agent, write the result back.

    new tickets → support request (+ link) → orchestrator → internal note on the ticket

A ticket is never processed twice: its link row is unique per helpdesk, so if two syncs
overlap, the second one's insert fails and it skips that ticket. Each ticket is committed
on its own, so one bad ticket doesn't stop the rest. A failed write-back is recorded in the
audit log; the request itself still stands in the console.
"""

import html
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.orchestrator import process_request
from app.agent.triage import Triager
from app.integrations.billing import BillingClient
from app.integrations.crm import CRMClient
from app.integrations.helpdesk import HelpdeskClient, HelpdeskError, HelpdeskTicket
from app.models import (
    Approval,
    AuditEvent,
    HelpdeskLink,
    HelpdeskSyncState,
    SupportRequest,
    TriageRecord,
)
from app.policy.risk import PolicyLimits
from app.services.audit import record_event

# Used when the ticket has no contact. It matches no CRM account, so anything that would
# change an account goes to a person.
UNKNOWN_SENDER = "unknown-sender@helpdesk.invalid"

STATUS_TEXT = {
    "ready_for_agent": "Ready for an agent: review the draft reply below and send it.",
    "awaiting_approval": "Waiting for approval in the agent console.",
    "needs_human": "Needs a person: the agent took no action.",
}


@dataclass
class SyncReport:
    provider: str
    fetched: int = 0
    created: int = 0
    skipped: int = 0
    notes_added: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def sync_once(
    session: Session,
    helpdesk: HelpdeskClient,
    *,
    crm: CRMClient,
    triager: Triager,
    billing: BillingClient,
    limits: PolicyLimits,
    lookback_hours: int = 24,
    batch_size: int = 25,
    sleep: Callable[[float], None] = time.sleep,
) -> SyncReport:
    report = SyncReport(provider=helpdesk.provider)
    state = session.get(HelpdeskSyncState, helpdesk.provider)
    if state is None:
        state = HelpdeskSyncState(provider=helpdesk.provider, cursor=None, last_result={})
        session.add(state)
        session.commit()
    since = state.cursor or datetime.now(UTC) - timedelta(hours=lookback_hours)

    try:
        tickets = helpdesk.list_new_tickets(since, batch_size)
    except HelpdeskError as exc:
        report.errors.append(str(exc))
        _finish(session, state, report)
        return report

    report.fetched = len(tickets)
    seen = set(
        session.scalars(
            select(HelpdeskLink.ticket_id).where(
                HelpdeskLink.provider == helpdesk.provider,
                HelpdeskLink.ticket_id.in_([t.id for t in tickets]),
            )
        )
    )
    for ticket in tickets:
        if ticket.id in seen or not _process_ticket(
            session,
            helpdesk,
            ticket,
            report,
            crm=crm,
            triager=triager,
            billing=billing,
            limits=limits,
            sleep=sleep,
        ):
            report.skipped += 1
        state.cursor = max(state.cursor or ticket.created_at, ticket.created_at)

    _finish(session, state, report)
    return report


def _process_ticket(
    session: Session,
    helpdesk: HelpdeskClient,
    ticket: HelpdeskTicket,
    report: SyncReport,
    *,
    crm: CRMClient,
    triager: Triager,
    billing: BillingClient,
    limits: PolicyLimits,
    sleep: Callable[[float], None],
) -> bool:
    """Returns False if another sync got to this ticket first."""
    sr = SupportRequest(
        channel=helpdesk.provider,
        customer_email=ticket.customer_email or UNKNOWN_SENDER,
        subject=ticket.subject,
        body=ticket.body,
    )
    session.add(sr)
    session.flush()
    session.add(
        HelpdeskLink(
            request_id=sr.id, provider=helpdesk.provider, ticket_id=ticket.id, ticket_url=ticket.url
        )
    )
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return False
    record_event(
        session,
        request_id=sr.id,
        event_type="request.received",
        actor=f"helpdesk:{helpdesk.provider}",
        payload={"channel": helpdesk.provider, "subject": ticket.subject, "ticket_id": ticket.id},
    )
    process_request(
        session, sr, crm=crm, triager=triager, billing=billing, limits=limits, sleep=sleep
    )
    report.created += 1

    try:
        note_id = helpdesk.add_internal_note(ticket.id, build_note(session, sr))
    except HelpdeskError as exc:
        report.errors.append(f"Ticket {ticket.id}: {exc}")
        record_event(
            session,
            request_id=sr.id,
            event_type="helpdesk.note_failed",
            actor="system",
            payload={"ticket_id": ticket.id, "error": str(exc)},
        )
    else:
        report.notes_added += 1
        record_event(
            session,
            request_id=sr.id,
            event_type="helpdesk.note_added",
            actor="system",
            payload={"ticket_id": ticket.id, "note_id": note_id},
        )
    session.commit()
    return True


def _finish(session: Session, state: HelpdeskSyncState, report: SyncReport) -> None:
    state.last_run_at = datetime.now(UTC)
    state.last_result = report.as_dict()
    session.commit()


def build_note(session: Session, sr: SupportRequest) -> str:
    """The internal note: what the agent found and decided, then the draft reply. Every
    value is escaped, because the draft and the ticket text come from outside."""
    triage = session.scalars(select(TriageRecord).where(TriageRecord.request_id == sr.id)).first()
    approval = session.scalars(
        select(Approval).where(Approval.request_id == sr.id).order_by(Approval.id.desc())
    ).first()
    human = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.request_id == sr.id, AuditEvent.event_type == "routed.human")
        .order_by(AuditEvent.id.desc())
    ).first()

    executed = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.request_id == sr.id, AuditEvent.event_type == "action.executed")
        .order_by(AuditEvent.id.desc())
    ).first()

    def e(value: object) -> str:
        return html.escape(str(value))

    lines = [f"<p><strong>Support agent:</strong> {e(STATUS_TEXT.get(sr.status, sr.status))}</p>"]
    facts = []
    if triage:
        result = triage.result
        facts.append(f"Category: {e(result.get('category', '').replace('_', ' '))}")
        facts.append(f"Proposed action: {e(result.get('proposed_action', '').replace('_', ' '))}")
        if result.get("evidence_slugs"):
            facts.append(f"Help articles used: {e(', '.join(result['evidence_slugs']))}")
    if executed and executed.payload.get("refund_id"):
        facts.append(
            f"Done: refunded ${e(executed.payload.get('amount_usd'))} in billing "
            f"({e(executed.payload['refund_id'])})"
        )
    if approval:
        facts.append(f"Waiting for: {e(approval.approver_role.replace('_', ' '))}")
        facts.extend(e(r) for r in approval.reasons)
    if human:
        facts.append(f"Why a person: {e(human.payload.get('reason', ''))}")
    if facts:
        lines.append("<ul>" + "".join(f"<li>{f}</li>" for f in facts) + "</ul>")
    if triage and sr.status != "needs_human" and triage.result.get("draft_reply"):
        draft = e(triage.result["draft_reply"]).replace("\n", "<br>")
        lines.append(f"<p><strong>Draft reply (not sent):</strong></p><p>{draft}</p>")
    lines.append(f"<p>Request {e(sr.id)} in the agent console.</p>")
    return "".join(lines)
