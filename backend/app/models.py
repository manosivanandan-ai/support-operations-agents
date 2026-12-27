"""Database tables.

Accounts and contacts stand in for a CRM. Knowledge articles stand in for an
internal knowledge base. Support requests and audit events are this system's own data.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Account(Base):
    """A customer company (mock CRM record)."""

    __tablename__ = "crm_accounts"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(20))  # starter | growth | enterprise
    mrr_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    csm_name: Mapped[str | None] = mapped_column(String(100))
    region: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="active")


class Contact(Base):
    """A person at a customer company (mock CRM record)."""

    __tablename__ = "crm_contacts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("crm_accounts.id"))
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(50))


class KnowledgeArticle(Base):
    """An internal help or policy article."""

    __tablename__ = "kb_articles"
    __table_args__ = (
        # Full-text search index over title + body (see services/knowledge.py).
        Index(
            "ix_kb_articles_fts",
            text("to_tsvector('english', title || ' ' || body)"),
            postgresql_using="gin",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(50))
    body: Mapped[str] = mapped_column(Text)


class SupportRequest(Base):
    """An incoming customer request, from any channel."""

    __tablename__ = "support_requests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(20))  # email | chat | crm
    customer_email: Mapped[str] = mapped_column(String(320), index=True)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="received")
    account_id: Mapped[str | None] = mapped_column(ForeignKey("crm_accounts.id"))
    # clock_timestamp() is the moment of the insert. now() is the start of the transaction,
    # so two requests saved in one transaction would get the same time and sort randomly.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AuditEvent(Base):
    """One step in the life of a request. Rows are only ever inserted, never updated."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("support_requests.id"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(50))
    actor: Mapped[str] = mapped_column(String(100))  # "system", "agent:<name>", "llm:<model>"
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TriageRecord(Base):
    """What the triage step (Claude or the offline rules) returned for a request."""

    __tablename__ = "triage_results"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("support_requests.id"), unique=True, index=True
    )
    triager: Mapped[str] = mapped_column(String(50))  # "claude" | "offline"
    model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(50))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Approval(Base):
    """A high-risk action waiting for (or decided by) the person the risk policy named."""

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_requests.id"), index=True)
    action: Mapped[dict[str, Any]] = mapped_column(JSONB)  # the proposed action, as JSON
    approver_role: Mapped[str] = mapped_column(String(50), index=True)
    reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|approved|rejected
    decided_by: Mapped[str | None] = mapped_column(String(100))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MockRefund(Base):
    """Refunds 'issued' by the mock billing system (stands in for Stripe, Chargebee, ...)."""

    __tablename__ = "billing_refunds"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("crm_accounts.id"))
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    reason: Mapped[str] = mapped_column(Text)
    # The same key always returns the same refund, so a retry can never refund twice.
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HelpdeskLink(Base):
    """Ties a support request to the helpdesk ticket it came from. The unique constraint
    means a ticket can never be processed twice, even if two syncs run at once."""

    __tablename__ = "helpdesk_links"
    __table_args__ = (UniqueConstraint("provider", "ticket_id", name="uq_helpdesk_ticket"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("support_requests.id"), unique=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(30))  # "hubspot"
    ticket_id: Mapped[str] = mapped_column(String(100))
    ticket_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HelpdeskSyncState(Base):
    """Where the last sync stopped, per helpdesk: tickets created after this are new."""

    __tablename__ = "helpdesk_sync_state"

    provider: Mapped[str] = mapped_column(String(30), primary_key=True)
    cursor: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
