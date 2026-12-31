"""The HTTP API: uv run uvicorn --factory incident_agents.api.app:create_app

An investigation takes about a minute, too long for one request. So POST only starts it and answers
with an id, and the client asks for the result later.

There is no login, and each investigation costs money. Keep the API on this machine.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import fastapi
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from incident_agents.config import load_settings
from incident_agents.orchestrator.report import to_markdown
from incident_agents.orchestrator.runner import (
    InvestigationError,
    create_investigation,
    load_state,
)
from incident_agents.state import IncidentReport, InvestigationState
from incident_agents.wiring import RUNS_DIR, run_investigation

MAX_RUNNING = 3

logger = logging.getLogger(__name__)

Investigate = Callable[[str], Awaitable[object]]  # Runs a saved investigation, given its id.
RunId = Annotated[str, fastapi.Path(pattern=r"^\d{8}-\d{6}-[0-9a-f]{4}$")]


class InvestigationRequest(BaseModel):
    incident: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2_000)
    ] = Field(
        description="What happened, with date and time in UTC.",
        examples=["Checkout returns error 500 since 14:05 UTC on 2026-03-02"],
    )


class InvestigationView(BaseModel):
    id: str
    status: Literal["running", "done", "failed"]
    incident: str
    failure: str | None = Field(description="Why there is no report, when the status is failed.")
    report: IncidentReport | None


def create_app(investigate: Investigate | None = None, runs_dir: Path = RUNS_DIR) -> FastAPI:
    if investigate is None:
        settings = load_settings()  # Here, so that a missing key stops the start, not a request.

        async def run_saved(run_id: str) -> None:
            await run_investigation(settings, "", run_id, lambda _who, _what: None)

        investigate = run_saved

    running: dict[str, asyncio.Task[None]] = {}

    async def work(run_id: str) -> None:
        try:
            await investigate(run_id)
        except InvestigationError:
            pass  # The reason is in the saved state.
        except Exception as error:
            # Only the type: the text of an unexpected error could contain anything, even a key.
            logger.error("Investigation %s stopped: %s", run_id, type(error).__name__)
        finally:
            del running[run_id]

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        for task in running.values():
            task.cancel()

    app = FastAPI(
        title="Incident Agents",
        description="Investigates incidents of ShopLite, a fictional store with synthetic data.",
        lifespan=lifespan,
    )
    # Blocks web pages that reach this machine through their own domain name (DNS rebinding).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    # These functions are async and read files directly on purpose. The event loop runs one at a
    # time, so a file is never read while an investigation replaces it, which Windows refuses.

    def view(state: InvestigationState) -> InvestigationView:
        progress: Literal["running", "done", "failed"] = "failed"
        if state.report:
            progress = "done"
        elif state.id in running:
            progress = "running"
        failure = state.failure or "It was interrupted before the end"
        return InvestigationView(
            id=state.id,
            status=progress,
            incident=state.incident,
            failure=failure if progress == "failed" else None,
            report=state.report,
        )

    def find(run_id: str) -> InvestigationState:
        try:
            return load_state(runs_dir, run_id)
        except InvestigationError as error:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/investigations", status_code=status.HTTP_202_ACCEPTED)
    async def start(
        body: InvestigationRequest, request: Request, response: Response
    ) -> InvestigationView:
        """Start an investigation. Calls the paid OpenAI API."""
        if len(running) >= MAX_RUNNING:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"{MAX_RUNNING} investigations are running. Wait for one to finish",
            )
        state = create_investigation(runs_dir, body.incident)
        # The dictionary also keeps the task alive: asyncio itself only holds a weak reference.
        running[state.id] = asyncio.create_task(work(state.id))
        response.headers["Location"] = str(request.url_for("read", run_id=state.id))
        return view(state)

    @app.get("/investigations/{run_id}")
    async def read(run_id: RunId) -> InvestigationView:
        """The status of an investigation, and its report when it is done."""
        return view(find(run_id))

    @app.get("/investigations/{run_id}/report", response_class=PlainTextResponse)
    async def read_report(run_id: RunId) -> str:
        """The report as Markdown, for people."""
        state = find(run_id)
        if state.report is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"No report yet. Status: {view(state).status}"
            )
        return to_markdown(state.report)

    return app
