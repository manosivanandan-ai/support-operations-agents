"""Request and response shapes for the HTTP API. FastAPI validates every input
against these, so bad input gets a clear 422 error instead of reaching the database."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.policy.risk import ActionType, RiskLevel

Channel = Literal["email", "chat", "crm"]
Plan = Literal["starter", "growth", "enterprise"]


class SupportRequestIn(BaseModel):
    channel: Channel
    customer_email: EmailStr
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20_000)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    plan: str
    mrr_usd: Decimal
    csm_name: str | None
    region: str
    status: str


class SupportRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel: str
    customer_email: str
    subject: str
    body: str
    status: str
    account_id: str | None
    created_at: datetime


class SupportRequestCreated(BaseModel):
    request: SupportRequestOut
    account: AccountOut | None


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    actor: str
    payload: dict[str, Any]
    created_at: datetime


class KnowledgeHit(BaseModel):
    slug: str
    title: str
    category: str
    snippet: str
    score: float


class ProposedActionIn(BaseModel):
    action_type: ActionType
    account_plan: Plan
    amount_usd: Decimal | None = None
    target_plan: Plan | None = None


class RiskDecisionOut(BaseModel):
    risk_level: RiskLevel
    requires_approval: bool
    approver_role: str | None
    reasons: list[str]


class TriageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    triager: str
    model: str | None
    prompt_version: str
    result: dict[str, Any]
    latency_ms: int


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: uuid.UUID
    action: dict[str, Any]
    approver_role: str
    reasons: list[str]
    status: str
    decided_by: str | None
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None


class SupportRequestSummary(BaseModel):
    id: uuid.UUID
    channel: str
    customer_email: str
    subject: str
    status: str
    category: str | None
    proposed_action: str | None
    created_at: datetime


class SupportRequestDetail(BaseModel):
    request: SupportRequestOut
    account: AccountOut | None
    triage: TriageOut | None
    approvals: list[ApprovalOut]


class ApprovalDecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    decided_by: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=2000)
