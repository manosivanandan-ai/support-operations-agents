from fastapi import APIRouter

from app.config import get_settings
from app.policy.risk import ProposedAction, evaluate
from app.schemas import ProposedActionIn, RiskDecisionOut

router = APIRouter(prefix="/policy", tags=["policy"])


@router.post("/evaluate", response_model=RiskDecisionOut)
def evaluate_action(action: ProposedActionIn) -> RiskDecisionOut:
    """Ask the risk policy what would happen to a proposed action. Changes nothing."""
    limits = get_settings().policy_limits()
    decision = evaluate(
        ProposedAction(
            action_type=action.action_type,
            account_plan=action.account_plan,
            amount_usd=action.amount_usd,
            target_plan=action.target_plan,
        ),
        limits,
    )
    return RiskDecisionOut(
        risk_level=decision.risk_level,
        requires_approval=decision.requires_approval,
        approver_role=decision.approver_role,
        reasons=decision.reasons,
    )
