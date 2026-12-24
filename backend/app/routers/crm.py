from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_session
from app.integrations.crm import MockCRM
from app.models import Account
from app.schemas import AccountOut

router = APIRouter(prefix="/crm", tags=["crm"])


@router.get("/accounts/lookup", response_model=AccountOut)
def lookup_account(
    email: str = Query(min_length=3, max_length=320), session: Session = Depends(get_session)
) -> Account:
    account = MockCRM(session).find_account_by_email(email)
    if account is None:
        raise HTTPException(status_code=404, detail="No account found for that email")
    return account


@router.get("/accounts/{account_id}", response_model=AccountOut)
def get_account(account_id: str, session: Session = Depends(get_session)) -> Account:
    account = MockCRM(session).get_account(account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account
