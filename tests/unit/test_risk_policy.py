"""Unit tests for the risk policy. No database, no network: these run in milliseconds."""

from decimal import Decimal

import pytest

from app.policy.risk import ActionType, PolicyLimits, ProposedAction, RiskLevel, evaluate


def refund(amount: str | None, plan: str = "growth") -> ProposedAction:
    return ProposedAction(
        action_type=ActionType.ISSUE_REFUND,
        account_plan=plan,
        amount_usd=Decimal(amount) if amount is not None else None,
    )


@pytest.mark.parametrize(
    ("amount", "level", "approver"),
    [
        ("49.00", RiskLevel.LOW, None),
        ("250.00", RiskLevel.LOW, None),  # the limit itself is still allowed
        ("250.01", RiskLevel.HIGH, "billing_lead"),
        ("5000.01", RiskLevel.HIGH, "finance_manager"),
    ],
)
def test_refund_thresholds(amount: str, level: RiskLevel, approver: str | None) -> None:
    decision = evaluate(refund(amount))
    assert decision.risk_level == level
    assert decision.approver_role == approver
    assert decision.requires_approval == (approver is not None)


@pytest.mark.parametrize("amount", [None, "0", "-10"])
def test_refund_without_positive_amount_is_blocked(amount: str | None) -> None:
    assert evaluate(refund(amount)).risk_level == RiskLevel.BLOCKED


def test_refund_limit_is_configurable() -> None:
    limits = PolicyLimits(refund_auto_approve_limit_usd=Decimal("100"))
    assert evaluate(refund("150"), limits).approver_role == "billing_lead"


def test_enterprise_downgrade_needs_csm() -> None:
    action = ProposedAction(ActionType.CHANGE_PLAN, account_plan="enterprise", target_plan="growth")
    decision = evaluate(action)
    assert decision.requires_approval
    assert decision.approver_role == "csm"


def test_self_serve_downgrade_and_upgrade_are_low_risk() -> None:
    down = ProposedAction(ActionType.CHANGE_PLAN, account_plan="growth", target_plan="starter")
    up = ProposedAction(ActionType.CHANGE_PLAN, account_plan="starter", target_plan="enterprise")
    assert evaluate(down).risk_level == RiskLevel.LOW
    assert evaluate(up).risk_level == RiskLevel.LOW


def test_plan_change_to_same_or_unknown_plan_is_blocked() -> None:
    same = ProposedAction(ActionType.CHANGE_PLAN, account_plan="growth", target_plan="growth")
    unknown = ProposedAction(ActionType.CHANGE_PLAN, account_plan="growth", target_plan="platinum")
    assert evaluate(same).risk_level == RiskLevel.BLOCKED
    assert evaluate(unknown).risk_level == RiskLevel.BLOCKED


@pytest.mark.parametrize("action_type", [ActionType.EXPORT_DATA, ActionType.DELETE_DATA])
def test_data_requests_always_need_compliance(action_type: ActionType) -> None:
    decision = evaluate(ProposedAction(action_type, account_plan="starter"))
    assert decision.approver_role == "compliance"


def test_replies_need_review_only_in_pilot_mode() -> None:
    action = ProposedAction(ActionType.SEND_REPLY, account_plan="growth")
    assert evaluate(action, PolicyLimits(pilot_mode=True)).requires_approval
    assert not evaluate(action, PolicyLimits(pilot_mode=False)).requires_approval


def test_internal_note_never_needs_approval() -> None:
    decision = evaluate(ProposedAction(ActionType.ADD_INTERNAL_NOTE, account_plan="enterprise"))
    assert decision.risk_level == RiskLevel.LOW
    assert not decision.requires_approval
