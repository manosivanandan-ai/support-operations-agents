"""Billing integration: the one external tool the agent can act through in v0.2.

Like the CRM, the app only knows the `BillingClient` interface. `MockBilling` saves
refunds to a Postgres table and can be told to fail, so failure handling can be tested.
"""

import uuid
from decimal import Decimal
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MockRefund


class IntegrationError(Exception):
    """A failure that retrying won't fix (bad input, account not found)."""


class TransientIntegrationError(IntegrationError):
    """A failure that may go away on retry (timeout, 503, connection reset)."""


class BillingClient(Protocol):
    def issue_refund(
        self, *, account_id: str, amount_usd: Decimal, reason: str, idempotency_key: str
    ) -> str:
        """Issue a refund and return its id. The same idempotency_key returns the same id."""
        ...


class MockBilling:
    def __init__(self, session: Session, fail_times: int = 0, permanent_failure: bool = False):
        self._session = session
        self._fail_times = fail_times  # fail this many calls with a transient error first
        self._permanent_failure = permanent_failure
        self.calls = 0

    def issue_refund(
        self, *, account_id: str, amount_usd: Decimal, reason: str, idempotency_key: str
    ) -> str:
        self.calls += 1
        if self._permanent_failure:
            raise IntegrationError("Billing rejected the refund")
        if self.calls <= self._fail_times:
            raise TransientIntegrationError("Billing service timed out")

        existing = self._session.scalars(
            select(MockRefund).where(MockRefund.idempotency_key == idempotency_key)
        ).first()
        if existing is not None:
            return existing.id

        refund = MockRefund(
            id=f"re_{uuid.uuid4().hex[:16]}",
            account_id=account_id,
            amount_usd=amount_usd,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        self._session.add(refund)
        self._session.flush()
        return refund.id
