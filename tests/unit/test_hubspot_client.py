"""The HubSpot client, against a fake HTTP server. No test ever calls HubSpot itself."""

import json
from datetime import UTC, datetime
from typing import Any

import httpx2 as httpx
import pytest

from app.integrations.helpdesk import HelpdeskError
from app.integrations.hubspot import NOTE_TO_TICKET, HubSpotHelpdesk

SEARCH_RESULT = {
    "total": 1,
    "results": [
        {
            "id": "9001",
            "properties": {
                "subject": "Duplicate payment",
                "content": "We were charged twice for December.",
                "createdate": "2026-12-27T04:10:00.000Z",
            },
            "createdAt": "2026-12-27T04:10:00.000Z",
            "updatedAt": "2026-12-27T04:10:00.000Z",
            "archived": False,
        }
    ],
}


class FakeHubSpot:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.responses: dict[tuple[str, str], list[httpx.Response]] = {}

    def add(self, method: str, path: str, *responses: httpx.Response) -> None:
        self.responses.setdefault((method, path), []).extend(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queue = self.responses.get((request.method, request.url.path))
        if not queue:
            return httpx.Response(404, json={"message": "not found"})
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def client(self, **kwargs: Any) -> HubSpotHelpdesk:
        return HubSpotHelpdesk(
            "pat-test-key",
            transport=httpx.MockTransport(self.handler),
            sleep=lambda _: None,
            **kwargs,
        )

    def body(self, index: int) -> Any:
        return json.loads(self.requests[index].content)


@pytest.fixture
def hubspot() -> FakeHubSpot:
    fake = FakeHubSpot()
    fake.add("POST", "/crm/v3/objects/tickets/search", httpx.Response(200, json=SEARCH_RESULT))
    fake.add(
        "GET",
        "/crm/v3/objects/tickets/9001/associations/contacts",
        httpx.Response(200, json={"results": [{"id": "55", "type": "ticket_to_contact"}]}),
    )
    fake.add(
        "POST",
        "/crm/v3/objects/contacts/batch/read",
        httpx.Response(
            200,
            json={"results": [{"id": "55", "properties": {"email": "Mia@HarbourHVAC.example"}}]},
        ),
    )
    return fake


def test_lists_tickets_with_the_contact_email(hubspot: FakeHubSpot) -> None:
    since = datetime(2026, 12, 27, 4, 0, tzinfo=UTC)
    (ticket,) = hubspot.client(portal_id="123").list_new_tickets(since, 25)

    assert ticket.id == "9001"
    assert ticket.subject == "Duplicate payment"
    assert ticket.body == "We were charged twice for December."
    assert ticket.customer_email == "mia@harbourhvac.example"
    assert ticket.created_at == datetime(2026, 12, 27, 4, 10, tzinfo=UTC)
    assert ticket.url == "https://app.hubspot.com/contacts/123/record/0-5/9001"

    search = hubspot.body(0)
    (flt,) = search["filterGroups"][0]["filters"]
    assert flt == {
        "propertyName": "createdate",
        "operator": "GTE",
        "value": str(int(since.timestamp() * 1000)),
    }
    assert search["sorts"] == [{"propertyName": "createdate", "direction": "ASCENDING"}]
    assert hubspot.requests[0].headers["Authorization"] == "Bearer pat-test-key"


def test_ticket_without_contact_or_content(hubspot: FakeHubSpot) -> None:
    hubspot.responses[("POST", "/crm/v3/objects/tickets/search")] = [
        httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "9002",
                        "properties": {"subject": "Help", "content": None},
                        "createdAt": "2026-12-27T04:20:00Z",
                    }
                ]
            },
        )
    ]
    hubspot.add(
        "GET",
        "/crm/v3/objects/tickets/9002/associations/contacts",
        httpx.Response(200, json={"results": []}),
    )
    (ticket,) = hubspot.client().list_new_tickets(datetime(2026, 12, 27, tzinfo=UTC), 25)

    assert ticket.customer_email is None
    assert ticket.body == "Help"
    assert ticket.url is None


def test_note_is_attached_to_the_ticket(hubspot: FakeHubSpot) -> None:
    hubspot.add("POST", "/crm/v3/objects/notes", httpx.Response(201, json={"id": "777"}))
    note_id = hubspot.client().add_internal_note("9001", "<p>Hello</p>")

    assert note_id == "777"
    body = hubspot.body(0)
    assert body["properties"]["hs_note_body"] == "<p>Hello</p>"
    assert body["properties"]["hs_timestamp"]
    assert body["associations"] == [
        {
            "to": {"id": "9001"},
            "types": [
                {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": NOTE_TO_TICKET}
            ],
        }
    ]


def test_rate_limit_is_retried(hubspot: FakeHubSpot) -> None:
    hubspot.add(
        "POST",
        "/crm/v3/objects/notes",
        httpx.Response(429, json={"message": "Too many requests"}),
        httpx.Response(201, json={"id": "778"}),
    )
    assert hubspot.client().add_internal_note("9001", "x") == "778"
    assert len(hubspot.requests) == 2


def test_missing_scope_fails_at_once_with_hubspots_message(hubspot: FakeHubSpot) -> None:
    hubspot.add(
        "POST",
        "/crm/v3/objects/notes",
        httpx.Response(403, json={"message": "This key is missing a required scope"}),
    )
    with pytest.raises(HelpdeskError) as error:
        hubspot.client().add_internal_note("9001", "x")

    assert "403" in str(error.value) and "missing a required scope" in str(error.value)
    assert error.value.transient is False
    assert len(hubspot.requests) == 1


def test_server_errors_give_up_after_retries(hubspot: FakeHubSpot) -> None:
    hubspot.add("POST", "/crm/v3/objects/notes", httpx.Response(503, text="unavailable"))
    with pytest.raises(HelpdeskError) as error:
        hubspot.client().add_internal_note("9001", "x")

    assert error.value.transient is True
    assert len(hubspot.requests) == 4
