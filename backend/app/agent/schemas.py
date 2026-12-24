"""The shape the triage step must return.

With Claude, this Pydantic model is turned into a JSON schema and sent as the response
format, so the model's answer is checked against it before any code uses it.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.policy.risk import ActionType


class Category(StrEnum):
    HOW_TO = "how_to"
    ACCESS = "access"
    BILLING = "billing"
    BUG = "bug"
    PLAN_CHANGE = "plan_change"
    DATA_REQUEST = "data_request"
    OTHER = "other"


class TriageResult(BaseModel):
    category: Category = Field(description="The single best category for the request.")
    confidence: float = Field(ge=0, le=1, description="How sure you are of the category, 0-1.")
    proposed_action: ActionType = Field(
        description=(
            "The one action a senior agent would take. Use send_reply when the answer is "
            "only information and nothing in any system needs to change."
        )
    )
    amount_usd: float | None = Field(
        default=None,
        description="For issue_refund or apply_credit only: the amount the customer is owed.",
    )
    target_plan: Literal["starter", "growth", "enterprise"] | None = Field(
        default=None, description="For change_plan only: the plan the customer wants."
    )
    evidence_slugs: list[str] = Field(
        description="Slugs of the knowledge articles your answer relies on. Only use given slugs."
    )
    needs_human: bool = Field(
        description=(
            "True for security incidents, legal threats, threats to cancel or escalate, "
            "or anything the articles don't cover."
        )
    )
    needs_human_reason: str | None = Field(default=None, description="Why, if needs_human.")
    draft_reply: str = Field(description="A reply to the customer for an agent to review.")
    rationale: str = Field(description="One or two sentences on why you chose this action.")
