from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict[str, str]:
    """Liveness and database check, used by Docker and the deployment platform."""
    session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
