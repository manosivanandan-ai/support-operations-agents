from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

REQUEST = {
    "channel": "chat",
    "customer_email": "ravi@coastlinepools.example",
    "subject": "Repeat visits",
    "body": "How do I set up a pool service that repeats every month?",
}


def test_list_requests_newest_first_with_category(client: TestClient) -> None:
    first = client.post("/requests", json=REQUEST).json()["request"]["id"]
    second = client.post("/requests", json={**REQUEST, "subject": "Second"}).json()["request"]["id"]

    items = client.get("/requests").json()

    ids = [i["id"] for i in items]
    assert ids.index(second) < ids.index(first)
    assert items[0]["category"] == "how_to"


def test_list_requests_filters_by_status(client: TestClient) -> None:
    client.post("/requests", json=REQUEST)  # a how-to question ends as ready_for_agent
    assert client.get("/requests", params={"status": "needs_human"}).json() == []
    assert len(client.get("/requests", params={"status": "ready_for_agent"}).json()) == 1


def test_list_rejects_unknown_status(client: TestClient) -> None:
    assert client.get("/requests", params={"status": "lost"}).status_code == 422


def test_console_is_served(client: TestClient) -> None:
    response = client.get("/console/")
    assert response.status_code == 200
    assert "Fieldlight Support Console" in response.text
    assert client.get("/", follow_redirects=False).headers["location"] == "/console/"
    assert client.get("/console/tour.js").status_code == 200


def test_demo_reset_is_hidden_unless_demo_mode(client: TestClient) -> None:
    assert client.get("/demo").json() == {"demo_mode": False}
    assert client.post("/demo/reset").status_code == 404


@pytest.fixture
def demo_mode(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings.cache_clear()
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db.example/demo")
    yield
    get_settings.cache_clear()


def test_demo_reset_clears_requests(client: TestClient, demo_mode: None) -> None:
    client.post("/requests", json=REQUEST)
    assert client.post("/demo/reset").json() == {"status": "reset"}
    assert client.get("/requests").json() == []
    # Seed data stays.
    assert client.get("/crm/accounts/ACC-1001").status_code == 200
