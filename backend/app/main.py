"""FastAPI application entry point. Run with: uvicorn app.main:app --reload"""

from fastapi import FastAPI

from app.routers import crm, health, knowledge, policy, requests


def create_app() -> FastAPI:
    app = FastAPI(
        title="Support Operations Agent",
        version="0.1.0",
        description=(
            "Receives support requests, gathers context from the CRM and knowledge base, "
            "and (from v0.2) proposes actions that a risk policy approves or routes to a human."
        ),
    )
    for router in (health.router, requests.router, knowledge.router, crm.router, policy.router):
        app.include_router(router)
    return app


app = create_app()
