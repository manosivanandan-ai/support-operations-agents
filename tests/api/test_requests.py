from fastapi.testclient import TestClient

KNOWN_CUSTOMER = {
    "channel": "email",
    "customer_email": "Accounts@HarbourHVAC.example",  # mixed case on purpose
    "subject": "Charged twice this month",
    "body": "Hi, we were charged twice for invoice INV-2291. Please refund one of them.",
}


def test_create_request_links_known_customer_to_account(client: TestClient) -> None:
    response = client.post("/requests", json=KNOWN_CUSTOMER)

    assert response.status_code == 201
    body = response.json()
    assert body["request"]["status"] == "received"
    assert body["request"]["customer_email"] == "accounts@harbourhvac.example"
    assert body["request"]["account_id"] == "ACC-1001"
    assert body["account"]["plan"] == "enterprise"


def test_create_request_writes_audit_trail(client: TestClient) -> None:
    request_id = client.post("/requests", json=KNOWN_CUSTOMER).json()["request"]["id"]

    events = client.get(f"/requests/{request_id}/audit").json()

    assert [e["event_type"] for e in events] == ["request.received", "crm.lookup"]
    assert events[1]["payload"] == {"found": True, "account_id": "ACC-1001"}


def test_unknown_customer_is_accepted_without_account(client: TestClient) -> None:
    payload = {**KNOWN_CUSTOMER, "customer_email": "someone@unknown.example"}
    response = client.post("/requests", json=payload)

    assert response.status_code == 201
    assert response.json()["account"] is None
    request_id = response.json()["request"]["id"]
    events = client.get(f"/requests/{request_id}/audit").json()
    assert events[1]["payload"] == {"found": False, "account_id": None}


def test_invalid_channel_is_rejected(client: TestClient) -> None:
    response = client.post("/requests", json={**KNOWN_CUSTOMER, "channel": "fax"})
    assert response.status_code == 422


def test_missing_request_returns_404(client: TestClient) -> None:
    response = client.get("/requests/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
