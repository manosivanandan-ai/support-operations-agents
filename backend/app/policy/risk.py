"""Risk policy: decides whether a proposed action may run, and who must approve it.

This module is deliberately plain Python with no AI and no database. The model may
*propose* an action, but whether that action is allowed is decided here, by rules a
person can read, test and change. See DECISIONS.md, decision 5.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum


class ActionType(StrEnum):
    ADD_INTERNAL_NOTE = "add_internal_note"
    SEND_REPLY = "send_reply"
    ISSUE_REFUND = "issue_refund"
    APPLY_CREDIT = "apply_credit"
    CHANGE_PLAN = "change_plan"
    TRANSFER_ADMIN = "transfer_admin"
    EXPORT_DATA = "export_data"
    DELETE_DATA = "delete_data"


class RiskLevel(StrEnum):
    LOW = "low"
    HIGH = "high"
    BLOCKED = "blocked"


PLAN_ORDER = {"starter": 0, "growth": 1, "enterprise": 2}


@dataclass(frozen=True)
class ProposedAction:
    action_type: ActionType
    account_plan: str
    amount_usd: Decimal | None = None
    target_plan: str | None = None


@dataclass(frozen=True)
class PolicyLimits:
    refund_auto_approve_limit_usd: Decimal = Decimal("250")
    refund_hard_limit_usd: Decimal = Decimal("5000")
    pilot_mode: bool = True


@dataclass(frozen=True)
class RiskDecision:
    risk_level: RiskLevel
    requires_approval: bool
    approver_role: str | None
    reasons: list[str] = field(default_factory=list)


def _low(reason: str) -> RiskDecision:
    return RiskDecision(
        RiskLevel.LOW, requires_approval=False, approver_role=None, reasons=[reason]
    )


def _needs(approver: str, reason: str, level: RiskLevel = RiskLevel.HIGH) -> RiskDecision:
    return RiskDecision(level, requires_approval=True, approver_role=approver, reasons=[reason])


def _blocked(reason: str) -> RiskDecision:
    return RiskDecision(
        RiskLevel.BLOCKED, requires_approval=False, approver_role=None, reasons=[reason]
    )


def evaluate(action: ProposedAction, limits: PolicyLimits | None = None) -> RiskDecision:
    """Return the risk decision for one proposed action. Never raises for bad input:
    anything the rules don't recognise is blocked, so the safe default is "don't act"."""
    limits = limits or PolicyLimits()

    match action.action_type:
        case ActionType.ADD_INTERNAL_NOTE:
            return _low("Internal notes are only visible to the support team.")

        case ActionType.SEND_REPLY:
            if limits.pilot_mode:
                return _needs(
                    "support_agent",
                    "Pilot mode: an agent reviews every customer-facing reply.",
                    level=RiskLevel.LOW,
                )
            return _low("Replies are sent automatically outside pilot mode.")

        case ActionType.ISSUE_REFUND | ActionType.APPLY_CREDIT:
            amount = action.amount_usd
            if amount is None or amount <= 0:
                return _blocked("A refund or credit needs a positive amount.")
            if amount > limits.refund_hard_limit_usd:
                return _needs(
                    "finance_manager",
                    f"Amount ${amount} is above the ${limits.refund_hard_limit_usd} hard limit.",
                )
            if amount > limits.refund_auto_approve_limit_usd:
                return _needs(
                    "billing_lead",
                    f"Amount ${amount} is above the ${limits.refund_auto_approve_limit_usd} "
                    "auto-approve limit.",
                )
            return _low(
                f"Amount ${amount} is within the ${limits.refund_auto_approve_limit_usd} limit."
            )

        case ActionType.CHANGE_PLAN:
            current = PLAN_ORDER.get(action.account_plan)
            target = PLAN_ORDER.get(action.target_plan or "")
            if current is None or target is None:
                return _blocked("Unknown current or target plan.")
            if target == current:
                return _blocked("Target plan is the same as the current plan.")
            if target < current and action.account_plan == "enterprise":
                return _needs("csm", "Enterprise downgrades need the account's CSM to approve.")
            return _low("Plan change within self-serve rules.")

        case ActionType.TRANSFER_ADMIN:
            return _needs("tier2_specialist", "Changing account ownership is security-sensitive.")

        case ActionType.EXPORT_DATA | ActionType.DELETE_DATA:
            return _needs(
                "compliance",
                "Data requests need identity verification and a compliance approver (GDPR).",
            )

    return _blocked(f"No rule for action type {action.action_type!r}.")  # pragma: no cover
