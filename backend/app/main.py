"""FastAPI application entry point. Run with: uvicorn app.main:app --reload"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.routers import approvals, crm, demo, health, helpdesk, knowledge, policy, requests

CONSOLE_DIR = Path(__file__).resolve().parents[2] / "frontend" / "console"


def create_app() -> FastAPI:
    app = FastAPI(
        title="Support Operations Agent",
        version="0.4.0",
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
        demo.router,
        helpdesk.router,
    ):
        app.include_router(router)

    # The agent console: plain HTML and JavaScript that calls the API above.
    if CONSOLE_DIR.is_dir():
        app.mount("/console", StaticFiles(directory=CONSOLE_DIR, html=True), name="console")

        @app.get("/", include_in_schema=False)
        def root() -> RedirectResponse:
            return RedirectResponse(url="/console/")

    return app


app = create_app()
