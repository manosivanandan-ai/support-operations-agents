"""Helpdesk sync: tickets come in, run through the agent, and get an internal note back."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.triage import OfflineTriager
from app.config import get_settings
from app.deps import get_helpdesk
from app.integrations.billing import MockBilling
from app.integrations.crm import MockCRM
from app.models import AuditEvent, HelpdeskLink, HelpdeskSyncState, SupportRequest
from app.policy.risk import PolicyLimits
from app.services.helpdesk_sync import UNKNOWN_SENDER, SyncReport, sync_once
from tests.fakes import FakeHelpdesk, ticket

LIMITS = PolicyLimits(refund_auto_approve_limit_usd=Decimal("250"))


def run(db_session: Session, helpdesk: FakeHelpdesk) -> SyncReport:
    return sync_once(
        db_session,
        helpdesk,
        crm=MockCRM(db_session),
        triager=OfflineTriager(),
        billing=MockBilling(db_session),
        limits=LIMITS,
        sleep=lambda _: None,
    )


def requests_for(db_session: Session, provider: str = "fakedesk") -> list[SupportRequest]:
    return list(
        db_session.scalars(
            select(SupportRequest)
            .join(HelpdeskLink, HelpdeskLink.request_id == SupportRequest.id)
            .where(HelpdeskLink.provider == provider)
            .order_by(SupportRequest.created_at)
        )
    )


def test_new_tickets_become_requests_with_a_note(db_session: Session) -> None:
    desk = FakeHelpdesk(
        [
            ticket(
                "101",
                "Duplicate payment",
                "We were charged twice, $49.",
                "mia.thornton@harbourhvac.example",
                30,
            ),
            ticket(
                "102",
                "Final warning",
                "Refund $89 or our lawyer acts.",
                "leo@brightwire.example",
                20,
            ),
        ]
    )
    report = run(db_session, desk)

    assert (report.fetched, report.created, report.skipped, report.notes_added) == (2, 2, 0, 2)
    assert report.errors == []
    first, second = requests_for(db_session)
    assert first.channel == "fakedesk" and first.status == "ready_for_agent"
    assert second.status == "needs_human"
    assert "Draft reply (not sent)" in desk.notes["101"][0]
    assert "Done: refunded $49.00" in desk.notes["101"][0]
    assert "Why a person" in desk.notes["102"][0]
    assert "Draft reply" not in desk.notes["102"][0]


def test_a_ticket_is_never_processed_twice(db_session: Session) -> None:
    desk = FakeHelpdesk(
        [
            ticket(
                "201", "Repeat visits", "How do I repeat a job?", "ravi@coastlinepools.example", 10
            )
        ]
    )
    run(db_session, desk)
    report = run(db_session, desk)

    assert (report.fetched, report.created, report.skipped) == (1, 0, 1)
    assert len(requests_for(db_session)) == 1
    assert len(desk.notes["201"]) == 1


def test_cursor_moves_to_the_newest_ticket(db_session: Session) -> None:
    desk = FakeHelpdesk(
        [
            ticket("301", "A", "How do I repeat a job?", None, 50),
            ticket("302", "B", "Hello", None, 5),
        ]
    )
    run(db_session, desk)
    state = db_session.get(HelpdeskSyncState, "fakedesk")
    assert state is not None and state.cursor == desk.tickets[1].created_at

    run(db_session, desk)
    assert desk.calls[-1] == desk.tickets[1].created_at


def test_ticket_without_a_contact_cannot_change_an_account(db_session: Session) -> None:
    desk = FakeHelpdesk([ticket("401", "Refund", "Charged twice, refund $49 please.", None, 5)])
    run(db_session, desk)

    (sr,) = requests_for(db_session)
    assert sr.customer_email == UNKNOWN_SENDER
    assert sr.status == "needs_human"


def test_note_failure_is_logged_and_the_request_kept(db_session: Session) -> None:
    desk = FakeHelpdesk(
        [ticket("501", "Repeat visits", "How do I repeat a job?", "ravi@coastlinepools.example", 5)]
    )
    desk.fail_notes = True
    report = run(db_session, desk)

    assert report.created == 1 and report.notes_added == 0
    assert "503" in report.errors[0]
    (sr,) = requests_for(db_session)
    events = db_session.scalars(select(AuditEvent.event_type).where(AuditEvent.request_id == sr.id))
    assert "helpdesk.note_failed" in list(events)


def test_helpdesk_down_is_reported_not_raised(db_session: Session) -> None:
    desk = FakeHelpdesk()
    desk.fail_list = True
    report = run(db_session, desk)

    assert report.created == 0 and "401" in report.errors[0]
    state = db_session.get(HelpdeskSyncState, "fakedesk")
    assert state is not None and state.last_result["errors"]


def test_note_escapes_html_from_the_ticket(db_session: Session) -> None:
    desk = FakeHelpdesk(
        [
            ticket(
                "601",
                "<script>alert(1)</script> map blank",
                "The dispatch map is blank <b>now</b>.",
                "ravi@coastlinepools.example",
                5,
            )
        ]
    )
    run(db_session, desk)
    assert "<script>" not in desk.notes["601"][0]


# -- HTTP endpoints ----------------------------------------------------------------------


def test_status_when_no_helpdesk_is_connected(client: TestClient) -> None:
    assert client.get("/helpdesk/status").json()["connected"] is False


def test_sync_endpoint_is_hidden_without_a_helpdesk(client: TestClient) -> None:
    assert client.post("/helpdesk/sync", headers={"X-Sync-Token": "x"}).status_code == 404


def test_sync_endpoint_needs_the_token(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    desk = FakeHelpdesk(
        [ticket("701", "Repeat visits", "How do I repeat a job?", "ravi@coastlinepools.example", 5)]
    )
    client.app.dependency_overrides[get_helpdesk] = lambda: desk  # type: ignore[attr-defined]
    monkeypatch.setenv("HELPDESK_SYNC_TOKEN", "s3cret-token")
    get_settings.cache_clear()
    try:
        assert client.post("/helpdesk/sync").status_code == 401
        assert client.post("/helpdesk/sync", headers={"X-Sync-Token": "wrong"}).status_code == 401

        response = client.post("/helpdesk/sync", headers={"X-Sync-Token": "s3cret-token"})
        assert response.status_code == 200
        assert response.json()["created"] == 1

        status = client.get("/helpdesk/status").json()
        assert status["connected"] is True
        assert status["last_result"]["created"] == 1
        assert "errors" not in status["last_result"]
    finally:
        monkeypatch.delenv("HELPDESK_SYNC_TOKEN")
        get_settings.cache_clear()
