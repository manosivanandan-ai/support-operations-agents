"""HubSpot Service Hub tickets, through HubSpot's CRM REST API (v3).

Authentication is a HubSpot service key (or a legacy private app token), sent as a Bearer
token. The key needs these scopes: tickets read and write, and contacts read. See
docs/HUBSPOT_SETUP.md for how to create one.

Calls used:
    POST  /crm/v3/objects/tickets/search          new tickets, oldest first
    GET   /crm/v3/objects/tickets/{id}/associations/contacts
    POST  /crm/v3/objects/contacts/batch/read      the contacts' email addresses
    POST  /crm/v3/objects/notes                    an internal note on the ticket

Free HubSpot accounts have no webhooks for this, so new tickets are found by polling.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx2 as httpx

from app.integrations.helpdesk import HelpdeskError, HelpdeskTicket

# HubSpot's default association type for "note to ticket" (associations guide).
NOTE_TO_TICKET = 228
RETRY_DELAYS_S = (1.0, 2.0, 4.0)
TICKET_PROPERTIES = ["subject", "content", "createdate", "hs_pipeline_stage"]


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class HubSpotHelpdesk:
    provider = "hubspot"

    def __init__(
        self,
        token: str,
        *,
        base_url: str = "https://api.hubapi.com",
        portal_id: str | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=15.0,
            transport=transport,
        )
        self._portal_id = portal_id
        self._sleep = sleep

    # -- HTTP with retries ---------------------------------------------------------------

    def _call(self, method: str, path: str, json: Any = None) -> Any:
        """Retry rate limits (429) and server errors with growing waits. Anything else
        (bad key, missing scope, bad request) fails at once with HubSpot's own message."""
        for attempt in range(len(RETRY_DELAYS_S) + 1):
            try:
                response = self._client.request(method, path, json=json)
            except httpx.TransportError as exc:
                error = HelpdeskError(f"HubSpot unreachable: {exc}", transient=True)
            else:
                if response.status_code < 400:
                    return response.json() if response.content else {}
                transient = response.status_code == 429 or response.status_code >= 500
                error = HelpdeskError(
                    f"HubSpot {method} {path} returned {response.status_code}: "
                    f"{self._message(response)}",
                    transient=transient,
                )
                if not transient:
                    raise error
            if attempt < len(RETRY_DELAYS_S):
                self._sleep(RETRY_DELAYS_S[attempt])
        raise error

    @staticmethod
    def _message(response: httpx.Response) -> str:
        try:
            return str(response.json().get("message", response.text[:200]))
        except ValueError:
            return response.text[:200]

    # -- HelpdeskClient ------------------------------------------------------------------

    def list_new_tickets(self, created_after: datetime, limit: int) -> list[HelpdeskTicket]:
        body = {
            "filterGroups": [
                {
                    "filters": [
                        {
                            "propertyName": "createdate",
                            "operator": "GTE",
                            "value": str(int(created_after.timestamp() * 1000)),
                        }
                    ]
                }
            ],
            "sorts": [{"propertyName": "createdate", "direction": "ASCENDING"}],
            "properties": TICKET_PROPERTIES,
            "limit": min(limit, 100),
        }
        results = self._call("POST", "/crm/v3/objects/tickets/search", body).get("results", [])
        tickets = []
        for row in results[:limit]:
            props = row.get("properties", {})
            subject = (props.get("subject") or "").strip() or "(no subject)"
            tickets.append(
                HelpdeskTicket(
                    id=str(row["id"]),
                    subject=subject[:300],
                    body=(props.get("content") or "").strip() or subject,
                    customer_email=self._contact_email(str(row["id"])),
                    created_at=_parse_time(props.get("createdate") or row["createdAt"]),
                    url=self._ticket_url(str(row["id"])),
                )
            )
        return tickets

    def add_internal_note(self, ticket_id: str, html: str) -> str:
        body = {
            "properties": {
                "hs_timestamp": datetime.now(UTC).isoformat(),
                "hs_note_body": html,
            },
            "associations": [
                {
                    "to": {"id": ticket_id},
                    "types": [
                        {
                            "associationCategory": "HUBSPOT_DEFINED",
                            "associationTypeId": NOTE_TO_TICKET,
                        }
                    ],
                }
            ],
        }
        return str(self._call("POST", "/crm/v3/objects/notes", body)["id"])

    # -- helpers -------------------------------------------------------------------------

    def _contact_email(self, ticket_id: str) -> str | None:
        links = self._call("GET", f"/crm/v3/objects/tickets/{ticket_id}/associations/contacts")
        ids = [str(r["id"]) for r in links.get("results", [])]
        if not ids:
            return None
        contacts = self._call(
            "POST",
            "/crm/v3/objects/contacts/batch/read",
            {"properties": ["email"], "inputs": [{"id": i} for i in ids[:10]]},
        )
        emails = [(c.get("properties") or {}).get("email") for c in contacts.get("results", [])]
        return next((e.lower() for e in emails if e), None)

    def _ticket_url(self, ticket_id: str) -> str | None:
        if not self._portal_id:
            return None
        return f"https://app.hubspot.com/contacts/{self._portal_id}/record/0-5/{ticket_id}"
