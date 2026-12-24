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
    Numeric,
    String,
    Text,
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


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
