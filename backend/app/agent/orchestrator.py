"""The orchestrator: runs the steps for one support request, in a fixed order.

    identify customer → retrieve evidence → triage → check evidence → risk policy → route

Routing:
    blocked or needs a human → status "needs_human"
    high risk                → an Approval row for the named role → "awaiting_approval"
    low risk                 → execute now → "ready_for_agent" (an agent reviews the draft)

Every step writes an audit event in the same transaction as its change. The caller
commits. See DECISIONS.md, decisions 1, 5 and 6.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.agent.prompts import EvidenceArticle
from app.agent.triage import TriageInput, Triager
from app.integrations.billing import BillingClient
from app.integrations.crm import CRMClient
from app.models import Account, Approval, KnowledgeArticle, SupportRequest, TriageRecord
from app.policy.risk import ActionType, PolicyLimits, ProposedAction, RiskLevel, evaluate
from app.services import knowledge
from app.services.audit import record_event
from app.services.executor import execute_action

# These actions change something on the customer's account, so we must know the account.
ACCOUNT_ACTIONS = {
    ActionType.ISSUE_REFUND,
    ActionType.APPLY_CREDIT,
    ActionType.CHANGE_PLAN,
    ActionType.TRANSFER_ADMIN,
    ActionType.EXPORT_DATA,
    ActionType.DELETE_DATA,
}


def _account_summary(account: Account | None) -> str:
    """Only what triage needs. No names, emails or payment details go to the model."""
    if account is None:
        return "No matching customer account was found for the sender."
    return (
        f"Plan: {account.plan}. Status: {account.status}. Region: {account.region}. "
        f"Has a dedicated CSM: {'yes' if account.csm_name else 'no'}."
    )


def _hand_to_human(session: Session, sr: SupportRequest, reason: str) -> None:
    sr.status = "needs_human"
    record_event(
        session,
        request_id=sr.id,
        event_type="routed.human",
        actor="system",
        payload={"reason": reason},
    )


def process_request(
    session: Session,
    sr: SupportRequest,
    *,
    crm: CRMClient,
    triager: Triager,
    billing: BillingClient,
    limits: PolicyLimits,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    # 1. Identify the customer.
    account = crm.find_account_by_email(sr.customer_email)
    sr.account_id = account.id if account else None
    record_event(
        session,
        request_id=sr.id,
        event_type="crm.lookup",
        actor="system",
        payload={"found": account is not None, "account_id": sr.account_id},
    )

    # 2. Retrieve evidence from the knowledge base.
    hits = knowledge.search(session, f"{sr.subject} {sr.body}", limit=3)
    record_event(
        session,
        request_id=sr.id,
        event_type="kb.search",
        actor="system",
        payload={"results": [{"slug": h.slug, "score": h.score} for h in hits]},
    )
    articles = {
        a.slug: a
        for a in session.query(KnowledgeArticle).filter(
            KnowledgeArticle.slug.in_([h.slug for h in hits])
        )
    }
    evidence = [
        EvidenceArticle(slug=h.slug, title=h.title, body=articles[h.slug].body) for h in hits
    ]

    # 3. Triage.
    outcome = triager.triage(
        TriageInput(
            subject=sr.subject,
            body=sr.body,
            account_summary=_account_summary(account),
            evidence=evidence,
        )
    )
    actor = f"llm:{outcome.model}" if outcome.model else f"triage:{outcome.triager}"
    record_event(
        session,
        request_id=sr.id,
        event_type="triage.completed" if outcome.result else "triage.failed",
        actor=actor,
        payload={
            "prompt_version": outcome.prompt_version,
            "latency_ms": outcome.latency_ms,
            "input_tokens": outcome.input_tokens,
            "output_tokens": outcome.output_tokens,
            "error": outcome.error,
            "category": outcome.result.category if outcome.result else None,
            "proposed_action": outcome.result.proposed_action if outcome.result else None,
        },
    )
    if outcome.result is None:
        _hand_to_human(session, sr, f"Triage failed: {outcome.error}")
        return
    result = outcome.result

    # 4. Check the evidence: keep only articles we actually gave the model.
    retrieved = {e.slug for e in evidence}
    unknown = [s for s in result.evidence_slugs if s not in retrieved]
    if unknown:
        result.evidence_slugs = [s for s in result.evidence_slugs if s in retrieved]
        record_event(
            session,
            request_id=sr.id,
            event_type="triage.unknown_evidence",
            actor="system",
            payload={"dropped_slugs": unknown},
        )
    session.add(
        TriageRecord(
            request_id=sr.id,
            triager=outcome.triager,
            model=outcome.model,
            prompt_version=outcome.prompt_version,
            result=result.model_dump(mode="json"),
            input_tokens=outcome.input_tokens,
            output_tokens=outcome.output_tokens,
            latency_ms=outcome.latency_ms,
        )
    )

    if result.needs_human:
        _hand_to_human(session, sr, result.needs_human_reason or "Triage asked for a human.")
        return
    if result.proposed_action in ACCOUNT_ACTIONS and account is None:
        _hand_to_human(session, sr, "Action needs a customer account, and none was found.")
        return

    # 5. Risk policy. The model proposed; the rules decide.
    action: dict[str, Any] = {
        "action_type": result.proposed_action.value,
        "amount_usd": f"{result.amount_usd:.2f}" if result.amount_usd is not None else None,
        "target_plan": result.target_plan,
    }
    decision = evaluate(
        ProposedAction(
            action_type=result.proposed_action,
            account_plan=account.plan if account else "starter",
            amount_usd=Decimal(action["amount_usd"]) if action["amount_usd"] else None,
            target_plan=result.target_plan,
        ),
        limits,
    )
    record_event(
        session,
        request_id=sr.id,
        event_type="policy.decision",
        actor="system",
        payload={
            "action": action,
            "risk_level": decision.risk_level,
            "approver_role": decision.approver_role,
            "reasons": decision.reasons,
        },
    )

    # 6. Route.
    if decision.risk_level == RiskLevel.BLOCKED:
        _hand_to_human(session, sr, "; ".join(decision.reasons))
        return
    if decision.risk_level == RiskLevel.HIGH:
        assert decision.approver_role is not None
        approval = Approval(
            request_id=sr.id,
            action=action,
            approver_role=decision.approver_role,
            reasons=decision.reasons,
        )
        session.add(approval)
        session.flush()
        sr.status = "awaiting_approval"
        record_event(
            session,
            request_id=sr.id,
            event_type="approval.requested",
            actor="system",
            payload={"approval_id": approval.id, "approver_role": decision.approver_role},
        )
        return

    # Low risk. (In pilot mode a reply "requires approval" by an agent: that review is the
    # "ready_for_agent" status, where an agent reads the draft before sending it.)
    _execute(session, sr, action, billing=billing, actor="system", sleep=sleep)


def _execute(
    session: Session,
    sr: SupportRequest,
    action: dict[str, Any],
    *,
    billing: BillingClient,
    actor: str,
    sleep: Callable[[float], None],
) -> None:
    result = execute_action(
        action, account_id=sr.account_id, request_id=str(sr.id), billing=billing, sleep=sleep
    )
    record_event(
        session,
        request_id=sr.id,
        event_type=f"action.{result.status}",
        actor=actor,
        payload={"action": action, "attempts": result.attempts, **result.detail},
    )
    if result.status == "failed":
        _hand_to_human(session, sr, f"Action failed: {result.detail.get('error')}")
    else:
        sr.status = "ready_for_agent"


def decide_approval(
    session: Session,
    approval: Approval,
    *,
    approve: bool,
    decided_by: str,
    note: str | None,
    billing: BillingClient,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Record a person's decision on a pending approval and, if approved, run the action."""
    sr = session.get(SupportRequest, approval.request_id)
    assert sr is not None
    approval.status = "approved" if approve else "rejected"
    approval.decided_by = decided_by
    approval.decision_note = note
    approval.decided_at = datetime.now(UTC)
    actor = f"user:{decided_by} ({approval.approver_role})"
    record_event(
        session,
        request_id=sr.id,
        event_type="approval.decided",
        actor=actor,
        payload={"approval_id": approval.id, "decision": approval.status, "note": note},
    )
    if approve:
        _execute(session, sr, approval.action, billing=billing, actor=actor, sleep=sleep)
    else:
        _hand_to_human(session, sr, f"Approval rejected: {note or 'no reason given'}")
