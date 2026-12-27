"""Helpdesk integration.

The agent reads new tickets from a helpdesk and writes its work back to them. The rest of
the app talks to the helpdesk only through the `HelpdeskClient` interface, so HubSpot today
and Zendesk or Freshdesk later are each one new class (see DECISIONS.md, decision 13).

What the agent writes back is an internal note for the support team. It never replies to
the customer from here: during the pilot a person reads the draft and sends it.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class HelpdeskTicket:
    id: str
    subject: str
    body: str
    customer_email: str | None
    created_at: datetime
    url: str | None = None


class HelpdeskError(Exception):
    """The helpdesk refused a call or could not be reached."""

    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


class HelpdeskClient(Protocol):
    provider: str

    def list_new_tickets(self, created_after: datetime, limit: int) -> list[HelpdeskTicket]:
        """Tickets created at or after `created_after`, oldest first, at most `limit`.
        The same ticket may come back on the next call; the sync skips ones it has seen."""
        ...

    def add_internal_note(self, ticket_id: str, html: str) -> str:
        """Add a note only the support team can see. Returns the note's id."""
        ...
