"""FastAPI application entry point. Run with: uvicorn app.main:app --reload"""

from fastapi import FastAPI

from app.routers import approvals, crm, health, knowledge, policy, requests


def create_app() -> FastAPI:
    app = FastAPI(
        title="Support Operations Agent",
        version="0.2.0",
        description=(
            "Receives support requests, gathers context from the CRM and knowledge base, "
            "proposes an action and a reply, and lets a risk policy decide whether the action "
            "runs, waits for approval, or goes to a human."
        ),
    )
    for router in (
        health.router,
        requests.router,
        approvals.router,
        knowledge.router,
        crm.router,
        policy.router,
    ):
        app.include_router(router)
    return app


app = create_app()
