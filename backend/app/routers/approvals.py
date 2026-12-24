"""Approval queue. A high-risk action waits here until the role the policy named decides.

Demo authentication: the caller's role comes from the X-Role header and their name from
the request body. That is enough to show that the role check happens on the server.
Real sign-in and permissions are what Project 5 (enterprise-ai-saas) demonstrates.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.orchestrator import decide_approval
from app.db import get_session
from app.deps import get_billing
from app.integrations.billing import BillingClient
from app.models import Approval
from app.schemas import ApprovalDecisionIn, ApprovalOut

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    status: str = Query(default="pending", pattern="^(pending|approved|rejected)$"),
    role: str | None = Query(default=None, max_length=50),
    session: Session = Depends(get_session),
) -> list[Approval]:
    stmt = select(Approval).where(Approval.status == status).order_by(Approval.created_at)
    if role:
        stmt = stmt.where(Approval.approver_role == role)
    return list(session.scalars(stmt))


@router.post("/{approval_id}/decision", response_model=ApprovalOut)
def decide(
    approval_id: int,
    payload: ApprovalDecisionIn,
    x_role: str = Header(min_length=1, max_length=50),
    session: Session = Depends(get_session),
    billing: BillingClient = Depends(get_billing),
) -> Approval:
    # Lock the row so two people pressing approve at once can't both run the action.
    approval = session.scalars(
        select(Approval).where(Approval.id == approval_id).with_for_update()
    ).first()
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    if x_role != approval.approver_role:
        raise HTTPException(
            status_code=403, detail=f"Only the {approval.approver_role} role can decide this."
        )
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail=f"Already {approval.status}.")

    decide_approval(
        session,
        approval,
        approve=payload.decision == "approve",
        decided_by=payload.decided_by,
        note=payload.note,
        billing=billing,
    )
    session.commit()
    return approval
