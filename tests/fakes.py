"""Test doubles: a triager that returns whatever the test sets up, and a helpdesk in memory."""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from app.agent.schemas import Category, TriageResult
from app.agent.triage import TriageInput, TriageOutcome
from app.integrations.helpdesk import HelpdeskError, HelpdeskTicket
from app.policy.risk import ActionType


def triage_result(**overrides: Any) -> TriageResult:
    fields: dict[str, Any] = {
        "category": Category.BILLING,
        "confidence": 0.9,
        "proposed_action": ActionType.ISSUE_REFUND,
        "amount_usd": 49.0,
        "target_plan": None,
        "evidence_slugs": ["refund-policy"],
        "needs_human": False,
        "needs_human_reason": None,
        "draft_reply": "Hi, we're looking into the duplicate charge. Fieldlight Support",
        "rationale": "Customer reports a duplicate charge with a stated amount.",
    }
    fields.update(overrides)
    return TriageResult(**fields)


class FakeTriager:
    def __init__(self, result: TriageResult | None = None, error: str | None = None) -> None:
        self.result = result
        self.error = error
        self.inputs: list[TriageInput] = []

    def triage(self, request: TriageInput) -> TriageOutcome:
        self.inputs.append(request)
        started = time.perf_counter()
        return TriageOutcome(
            triager="fake",
            prompt_version="test",
            result=self.result,
            error=self.error,
            model="fake-model",
            input_tokens=100,
            output_tokens=50,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class FakeHelpdesk:
    """A helpdesk held in memory. Tests add tickets and read back the notes."""

    provider = "fakedesk"

    def __init__(self, tickets: list[HelpdeskTicket] | None = None) -> None:
        self.tickets = list(tickets or [])
        self.notes: dict[str, list[str]] = {}
        self.fail_notes = False
        self.fail_list = False
        self.calls: list[datetime] = []

    def list_new_tickets(self, created_after: datetime, limit: int) -> list[HelpdeskTicket]:
        self.calls.append(created_after)
        if self.fail_list:
            raise HelpdeskError("HubSpot returned 401: bad key", transient=False)
        found = sorted(
            (t for t in self.tickets if t.created_at >= created_after), key=lambda t: t.created_at
        )
        return found[:limit]

    def add_internal_note(self, ticket_id: str, html: str) -> str:
        if self.fail_notes:
            raise HelpdeskError("HubSpot returned 503: unavailable", transient=True)
        self.notes.setdefault(ticket_id, []).append(html)
        return f"note-{ticket_id}-{len(self.notes[ticket_id])}"


def ticket(
    ticket_id: str, subject: str, body: str, email: str | None, minutes_ago: int
) -> HelpdeskTicket:
    return HelpdeskTicket(
        id=ticket_id,
        subject=subject,
        body=body,
        customer_email=email,
        created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
    )
