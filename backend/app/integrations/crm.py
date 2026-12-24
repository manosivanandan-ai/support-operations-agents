"""CRM integration.

The rest of the app talks to the CRM only through the `CRMClient` interface. Today the
implementation reads mock records from Postgres. Swapping in a real CRM (Salesforce,
HubSpot, ...) means writing one new class with the same two methods; nothing else changes.
Timeouts and retries for a real network CRM are planned for v0.3 (see BUILD_PLAN.md).
"""

from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Contact


class CRMClient(Protocol):
    def get_account(self, account_id: str) -> Account | None: ...

    def find_account_by_email(self, email: str) -> Account | None: ...


class MockCRM:
    """CRM backed by the seeded crm_accounts and crm_contacts tables."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_account(self, account_id: str) -> Account | None:
        return self._session.get(Account, account_id)

    def find_account_by_email(self, email: str) -> Account | None:
        stmt = (
            select(Account)
            .join(Contact, Contact.account_id == Account.id)
            .where(Contact.email == email.lower())
        )
        return self._session.scalars(stmt).first()
