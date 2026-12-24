"""Shared test setup.

Tests run against a real PostgreSQL database, because the app relies on Postgres
features (full-text search, JSONB). Each test runs inside a transaction that is rolled
back at the end, so tests never see each other's data.

Set TEST_DATABASE_URL to point at your test database (see README, "Run the tests").
"""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.agent.triage import OfflineTriager, Triager
from app.db import Base, get_session
from app.deps import get_billing, get_triager
from app.integrations.billing import MockBilling
from app.main import create_app
from scripts.init_db import seed

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://support_ops:support_ops@localhost:5432/support_ops_test",
)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    engine = create_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    # Commits inside the app become savepoints, and everything is undone after the test.
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def triager() -> Triager:
    """The triager the app uses in a test. Tests that need a specific answer override it."""
    return OfflineTriager()


@pytest.fixture
def billing(db_session: Session) -> MockBilling:
    return MockBilling(db_session)


@pytest.fixture
def client(db_session: Session, triager: Triager, billing: MockBilling) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_triager] = lambda: triager
    app.dependency_overrides[get_billing] = lambda: billing
    with TestClient(app) as test_client:
        yield test_client
