"""The HTTP API with a fake investigation: no model and no servers."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from incident_agents.api import app as api
from incident_agents.config import ConfigError, Settings
from incident_agents.orchestrator.runner import (
    InvestigationError,
    create_investigation,
    load_state,
    save_state,
)
from incident_agents.state import IncidentReport

INCIDENT = "Checkout returns error 500 since 14:05 UTC"
BASE = "http://127.0.0.1:8000"


def open_client(runs_dir: Path, investigate: Callable[[str], Awaitable[object]]) -> TestClient:
    return TestClient(api.create_app(investigate, runs_dir), base_url=BASE)


def start(client: TestClient, incident: str = INCIDENT) -> dict[str, Any]:
    answer = client.post("/investigations", json={"incident": incident})
    assert answer.status_code == 202
    body: dict[str, Any] = answer.json()
    assert answer.headers["location"] == f"{BASE}/investigations/{body['id']}"
    return body


def wait(client: TestClient, run_id: str) -> dict[str, Any]:
    for _ in range(200):
        body: dict[str, Any] = client.get(f"/investigations/{run_id}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.01)
    raise AssertionError("The investigation did not end")


def test_start_wait_and_read_the_report(tmp_path: Path) -> None:
    async def investigate(run_id: str) -> None:
        state = load_state(tmp_path, run_id)
        await asyncio.sleep(0.05)
        state.report = IncidentReport(
            incident=state.incident,
            root_cause="The sweep job leaks connections",
            confidence=0.9,
            reasoning="It adds up",
            evidence=[],
            timeline=[],
            actions=[],
            unconfirmed=[],
            gaps=[],
        )
        save_state(tmp_path, state)

    with open_client(tmp_path, investigate) as client:
        started = start(client)
        assert (started["status"], started["incident"]) == ("running", INCIDENT)
        early = client.get(f"/investigations/{started['id']}/report")
        assert early.status_code == 409
        done = wait(client, started["id"])
        assert done["status"] == "done"
        assert done["report"]["root_cause"] == "The sweep job leaks connections"
        report = client.get(f"/investigations/{started['id']}/report")
        assert report.headers["content-type"].startswith("text/plain")
        assert report.text.startswith("# Incident report")


def test_a_failed_investigation_says_why(tmp_path: Path) -> None:
    async def investigate(run_id: str) -> None:
        state = load_state(tmp_path, run_id)
        state.failure = "OpenAI request failed: RateLimitError"
        save_state(tmp_path, state)
        raise InvestigationError("failed", run_id)

    with open_client(tmp_path, investigate) as client:
        body = wait(client, start(client)["id"])
    assert (body["status"], body["report"]) == ("failed", None)
    assert body["failure"] == "OpenAI request failed: RateLimitError"


def test_an_unexpected_error_does_not_leak_its_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def investigate(_run_id: str) -> None:
        raise RuntimeError("secret")

    with open_client(tmp_path, investigate) as client:
        body = wait(client, start(client)["id"])
    assert body["status"] == "failed"
    assert "RuntimeError" in caplog.text
    assert "secret" not in caplog.text + str(body)


def test_too_many_at_once_are_refused(tmp_path: Path) -> None:
    async def investigate(_run_id: str) -> None:
        await asyncio.sleep(60)

    with open_client(tmp_path, investigate) as client:
        first = start(client)
        for _ in range(api.MAX_RUNNING - 1):
            start(client)
        assert client.post("/investigations", json={"incident": INCIDENT}).status_code == 429
    # Stopping the API stops them, and the next start knows that they did not finish.
    with open_client(tmp_path, investigate) as client:
        body = client.get(f"/investigations/{first['id']}").json()
    assert (body["status"], body["failure"]) == ("failed", "It was interrupted before the end")


@pytest.mark.parametrize("incident", ["", " " * 50, "short", "x" * 2_001])
def test_a_useless_incident_is_refused_before_it_costs_money(tmp_path: Path, incident: str) -> None:
    async def investigate(_run_id: str) -> None:
        raise AssertionError("Must not start")

    with open_client(tmp_path, investigate) as client:
        assert client.post("/investigations", json={"incident": incident}).status_code == 422
    assert list(tmp_path.iterdir()) == []


def test_unknown_ids_and_paths_are_refused(tmp_path: Path) -> None:
    async def investigate(_run_id: str) -> None: ...

    with open_client(tmp_path / "runs", investigate) as client:
        assert client.get("/investigations/20260101-000000-abcd").status_code == 404
        assert client.get("/investigations/..%2F..%2Fsecret").status_code in (404, 422)


def test_a_web_page_cannot_use_the_api(tmp_path: Path) -> None:
    async def investigate(_run_id: str) -> None: ...

    with open_client(tmp_path, investigate) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/health", headers={"Host": "evil.example"}).status_code == 400
        # A browser may send this to another site without asking first. It is not JSON, so refuse.
        plain = {"Content-Type": "text/plain"}
        body = f'{{"incident": "{INCIDENT}"}}'
        assert client.post("/investigations", content=body, headers=plain).status_code == 422


def test_the_real_api_does_not_start_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> Settings:
        raise ConfigError("OPENAI_API_KEY is empty")

    monkeypatch.setattr(api, "load_settings", fail)
    with pytest.raises(ConfigError):
        api.create_app()


def test_a_created_investigation_is_saved_before_it_runs(tmp_path: Path) -> None:
    state = create_investigation(tmp_path, INCIDENT)
    assert load_state(tmp_path, state.id) == state
