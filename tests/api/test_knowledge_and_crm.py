from fastapi.testclient import TestClient


def test_search_finds_refund_policy_for_refund_question(client: TestClient) -> None:
    hits = client.get("/knowledge/search", params={"q": "refund approval limit"}).json()
    assert hits[0]["slug"] == "refund-policy"


def test_search_handles_a_full_customer_message(client: TestClient) -> None:
    # A whole sentence rarely matches every word; the fallback search still finds evidence.
    question = "our only admin left the company and now nobody can log in, help!"
    slugs = [h["slug"] for h in client.get("/knowledge/search", params={"q": question}).json()]
    assert "sso-admin-lockout" in slugs


def test_search_with_no_match_returns_empty_list(client: TestClient) -> None:
    assert client.get("/knowledge/search", params={"q": "xylophone"}).json() == []


def test_crm_lookup_by_email(client: TestClient) -> None:
    response = client.get("/crm/accounts/lookup", params={"email": "leo@brightwire.example"})
    assert response.status_code == 200
    assert response.json()["id"] == "ACC-1003"


def test_crm_unknown_account_returns_404(client: TestClient) -> None:
    assert client.get("/crm/accounts/ACC-9999").status_code == 404


def test_policy_endpoint_routes_large_refund_for_approval(client: TestClient) -> None:
    response = client.post(
        "/policy/evaluate",
        json={"action_type": "issue_refund", "account_plan": "growth", "amount_usd": "900"},
    )
    assert response.status_code == 200
    assert response.json()["approver_role"] == "billing_lead"
