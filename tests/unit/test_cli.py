from pathlib import Path

import pytest
from typer.testing import CliRunner

from incident_agents import cli
from incident_agents.config import ConfigError, Settings
from incident_agents.observability.trace import recording, span
from incident_agents.orchestrator.runner import InvestigationError, OnEvent
from incident_agents.state import IncidentReport, InvestigationState

SETTINGS = Settings.model_validate({"openai_api_key": "fake", "openai_model": "fake"})
REPORT = IncidentReport(
    incident="checkout is down",
    root_cause=None,
    confidence=0.2,
    reasoning="Nothing found",
    evidence=[],
    timeline=[],
    actions=[],
    unconfirmed=["Everything"],
    gaps=[],
)


def test_missing_key_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> Settings:
        raise ConfigError("OPENAI_API_KEY is empty")

    monkeypatch.setattr(cli, "load_settings", fail)
    result = CliRunner().invoke(cli.app, ["investigate", "checkout is down"])
    assert result.exit_code == 1
    assert "OPENAI_API_KEY is empty" in result.output


def test_prints_the_report(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(_s: Settings, incident: str, run_id: str, on_event: OnEvent) -> object:
        assert (incident, run_id) == ("checkout is down", "")
        on_event("logs", "searching\nnow")
        return InvestigationState(id="abc", incident=incident, report=REPORT)

    monkeypatch.setattr(cli, "load_settings", lambda: SETTINGS)
    monkeypatch.setattr(cli, "run_investigation", run)
    result = CliRunner().invoke(cli.app, ["investigate", "checkout is down"])
    assert result.exit_code == 0
    assert "[logs] searching now" in result.output
    assert "Not confirmed." in result.output
    assert "runs/abc" in result.output


def test_failure_says_which_run_to_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(_s: Settings, incident: str, run_id: str, _on_event: OnEvent) -> object:
        assert (incident, run_id) == ("", "abc")
        raise InvestigationError("down (investigation abc)")

    monkeypatch.setattr(cli, "load_settings", lambda: SETTINGS)
    monkeypatch.setattr(cli, "run_investigation", run)
    result = CliRunner().invoke(cli.app, ["resume", "abc"])
    assert result.exit_code == 1
    assert "investigation abc" in result.output


def test_trace_shortens_long_texts_unless_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "abc").mkdir()
    with (
        recording(tmp_path / "abc" / "trace.jsonl"),
        span("investigation", "abc", "x" * 500),
    ):
        pass
    monkeypatch.setattr(cli, "RUNS_DIR", tmp_path)
    short = CliRunner().invoke(cli.app, ["trace", "abc"])
    full = CliRunner().invoke(cli.app, ["trace", "abc", "--full"])
    assert short.exit_code == full.exit_code == 0
    assert "x" * 500 not in short.output
    assert "x" * 500 in full.output


def test_trace_of_an_unknown_run_is_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli, "RUNS_DIR", tmp_path)
    result = CliRunner().invoke(cli.app, ["trace", "nope"])
    assert result.exit_code == 1
    assert "there is no trace for nope" in result.output


def test_each_agent_has_its_color_only_in_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(_s: Settings, incident: str, _run_id: str, on_event: OnEvent) -> object:
        on_event("logs", "x" * 500)
        return InvestigationState(id="abc", incident=incident, report=REPORT)

    monkeypatch.setattr(cli, "load_settings", lambda: SETTINGS)
    monkeypatch.setattr(cli, "run_investigation", run)
    plain = CliRunner().invoke(cli.app, ["investigate", "checkout is down"])
    colored = CliRunner().invoke(cli.app, ["investigate", "checkout is down"], color=True)
    assert "[logs] xxx" in plain.output
    assert "x" * 500 not in plain.output
    assert "\x1b[" not in plain.output
    assert "\x1b[36m" in colored.output
