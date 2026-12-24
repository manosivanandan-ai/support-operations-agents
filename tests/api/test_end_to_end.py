"""End-to-end flow: request → CRM → knowledge → triage → policy → execute or approve.

Triage is faked here so each test controls exactly what "the model" proposed. The point is
to prove that the rules, not the model, decide what happens next.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.billing import MockBilling
from app.models import MockRefund
from app.policy.risk import ActionType
from tests.fakes import FakeTriager, triage_result

REFUND_REQUEST = {
    "channel": "email",
    "customer_email": "sofia@kestrelplumbing.example",  # Growth plan account ACC-1002
    "subject": "Charged twice",
    "body": "We were charged twice this month. Please refund the duplicate charge.",
}


@pytest.fixture
def triager() -> FakeTriager:
    return FakeTriager(triage_result())


def events(client: TestClient, request_id: str) -> list[str]:
    return [e["event_type"] for e in client.get(f"/requests/{request_id}/audit").json()]


def test_small_refund_runs_without_approval(client: TestClient, db_session: Session) -> None:
    body = client.post("/requests", json=REFUND_REQUEST).json()

    assert body["request"]["status"] == "ready_for_agent"
    assert body["triage"]["result"]["proposed_action"] == "issue_refund"
    assert body["approvals"] == []
    assert events(client, body["request"]["id"]) == [
        "request.received",
        "crm.lookup",
        "kb.search",
        "triage.completed",
        "policy.decision",
        "action.executed",
    ]
    refund = db_session.scalars(select(MockRefund)).one()
    assert str(refund.amount_usd) == "49.00"
    assert refund.account_id == "ACC-1002"


def test_large_refund_waits_for_billing_lead(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(amount_usd=900)
    body = client.post("/requests", json=REFUND_REQUEST).json()

    assert body["request"]["status"] == "awaiting_approval"
    assert body["approvals"][0]["approver_role"] == "billing_lead"
    assert "action.executed" not in events(client, body["request"]["id"])

    pending = client.get("/approvals", params={"role": "billing_lead"}).json()
    assert [a["id"] for a in pending] == [body["approvals"][0]["id"]]


def test_only_the_named_role_can_approve(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(amount_usd=900)
    body = client.post("/requests", json=REFUND_REQUEST).json()
    approval_id = body["approvals"][0]["id"]
    decision = {"decision": "approve", "decided_by": "Asha", "note": "Confirmed in billing"}

    wrong = client.post(
        f"/approvals/{approval_id}/decision", json=decision, headers={"X-Role": "support_agent"}
    )
    assert wrong.status_code == 403

    right = client.post(
        f"/approvals/{approval_id}/decision", json=decision, headers={"X-Role": "billing_lead"}
    )
    assert right.status_code == 200
    assert right.json()["status"] == "approved"

    detail = client.get(f"/requests/{body['request']['id']}").json()
    assert detail["request"]["status"] == "ready_for_agent"
    audit = client.get(f"/requests/{body['request']['id']}/audit").json()
    assert [e["event_type"] for e in audit][-2:] == ["approval.decided", "action.executed"]
    assert audit[-1]["actor"] == "user:Asha (billing_lead)"


def test_an_approval_can_only_be_decided_once(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(amount_usd=900)
    approval_id = client.post("/requests", json=REFUND_REQUEST).json()["approvals"][0]["id"]
    decision = {"decision": "approve", "decided_by": "Asha"}
    headers = {"X-Role": "billing_lead"}

    assert client.post(f"/approvals/{approval_id}/decision", json=decision, headers=headers)
    again = client.post(f"/approvals/{approval_id}/decision", json=decision, headers=headers)
    assert again.status_code == 409


def test_rejected_approval_goes_to_a_human(
    client: TestClient, triager: FakeTriager, db_session: Session
) -> None:
    triager.result = triage_result(amount_usd=900)
    body = client.post("/requests", json=REFUND_REQUEST).json()
    client.post(
        f"/approvals/{body['approvals'][0]['id']}/decision",
        json={"decision": "reject", "decided_by": "Asha", "note": "Only one charge went through"},
        headers={"X-Role": "billing_lead"},
    )
    assert client.get(f"/requests/{body['request']['id']}").json()["request"]["status"] == (
        "needs_human"
    )
    assert db_session.scalars(select(MockRefund)).first() is None


def test_enterprise_downgrade_needs_the_csm(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(
        category="plan_change",
        proposed_action=ActionType.CHANGE_PLAN,
        amount_usd=None,
        target_plan="growth",
    )
    request = {**REFUND_REQUEST, "customer_email": "mia.thornton@harbourhvac.example"}
    body = client.post("/requests", json=request).json()
    assert body["approvals"][0]["approver_role"] == "csm"


def test_how_to_question_only_drafts_a_reply(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(
        category="how_to", proposed_action=ActionType.SEND_REPLY, amount_usd=None
    )
    body = client.post("/requests", json=REFUND_REQUEST).json()
    assert body["request"]["status"] == "ready_for_agent"
    assert events(client, body["request"]["id"])[-1] == "action.no_change"


def test_model_asking_for_a_human_is_respected(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(needs_human=True, needs_human_reason="Legal threat")
    body = client.post("/requests", json=REFUND_REQUEST).json()
    assert body["request"]["status"] == "needs_human"
    assert body["approvals"] == []


def test_triage_failure_goes_to_a_human(client: TestClient, triager: FakeTriager) -> None:
    triager.result, triager.error = None, "refusal"
    body = client.post("/requests", json=REFUND_REQUEST).json()
    assert body["request"]["status"] == "needs_human"
    assert body["triage"] is None
    assert "triage.failed" in events(client, body["request"]["id"])


def test_refund_for_unknown_customer_goes_to_a_human(client: TestClient) -> None:
    request = {**REFUND_REQUEST, "customer_email": "stranger@unknown.example"}
    body = client.post("/requests", json=request).json()
    assert body["request"]["status"] == "needs_human"


def test_invented_evidence_is_dropped_and_logged(client: TestClient, triager: FakeTriager) -> None:
    triager.result = triage_result(evidence_slugs=["refund-policy", "made-up-article"])
    body = client.post("/requests", json=REFUND_REQUEST).json()
    assert "made-up-article" not in body["triage"]["result"]["evidence_slugs"]
    assert "triage.unknown_evidence" in events(client, body["request"]["id"])


def test_billing_failure_goes_to_a_human(client: TestClient, billing: MockBilling) -> None:
    billing._permanent_failure = True
    body = client.post("/requests", json=REFUND_REQUEST).json()
    assert body["request"]["status"] == "needs_human"
    assert "action.failed" in events(client, body["request"]["id"])


def test_model_never_sees_contact_details(client: TestClient, triager: FakeTriager) -> None:
    client.post("/requests", json=REFUND_REQUEST)
    summary = triager.inputs[0].account_summary
    assert "Plan: growth" in summary
    assert "sofia" not in summary.lower()
    assert "Kestrel" not in summary
