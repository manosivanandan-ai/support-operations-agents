import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize(
    "given",
    [
        "postgres://u:p@host.example/db?sslmode=require",
        "postgresql://u:p@host.example/db?sslmode=require",
        "postgresql+psycopg://u:p@host.example/db?sslmode=require",
    ],
)
def test_hosted_database_urls_use_the_psycopg_driver(given: str) -> None:
    settings = Settings(database_url=given)
    assert settings.database_url == "postgresql+psycopg://u:p@host.example/db?sslmode=require"


def test_demo_mode_refuses_to_start_without_a_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="DATABASE_URL is not set"):
        Settings(demo_mode=True, _env_file=None)  # type: ignore[call-arg]


def test_demo_mode_starts_with_a_hosted_database() -> None:
    settings = Settings(demo_mode=True, database_url="postgres://u:p@db.example/app")
    assert settings.demo_mode


def test_hubspot_needs_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HELPDESK", "hubspot")
    monkeypatch.delenv("HUBSPOT_TOKEN", raising=False)
    with pytest.raises(ValueError, match="HUBSPOT_TOKEN is not set"):
        Settings(_env_file=None)


def test_unknown_helpdesk_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HELPDESK", "zendesk")
    with pytest.raises(ValueError, match="HELPDESK must be"):
        Settings(_env_file=None)
