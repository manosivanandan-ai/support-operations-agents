import pytest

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
