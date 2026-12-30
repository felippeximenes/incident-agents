import pytest
from typer.testing import CliRunner

from incident_agents import cli
from incident_agents.agents.base import AgentResult
from incident_agents.config import ConfigError, Settings
from incident_agents.state import Finding


def test_missing_key_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> Settings:
        raise ConfigError("OPENAI_API_KEY is empty")

    monkeypatch.setattr(cli, "load_settings", fail)
    result = CliRunner().invoke(cli.app, ["investigate", "checkout is down"])
    assert result.exit_code == 2
    assert "OPENAI_API_KEY is empty" in result.output


@pytest.mark.parametrize(
    ("agent_result", "exit_code", "expected"),
    [
        (
            AgentResult(
                finding=Finding(
                    hypothesis="Pool", confidence=0.9, evidence=[], open_questions=["Why?"]
                )
            ),
            0,
            "90% confidence",
        ),
        (AgentResult(failure="model refused"), 1, "NO FINDING: model refused"),
    ],
)
def test_prints_the_finding_or_the_failure(
    monkeypatch: pytest.MonkeyPatch, agent_result: AgentResult, exit_code: int, expected: str
) -> None:
    async def investigate(_settings: Settings, _incident: str) -> AgentResult:
        return agent_result

    settings = Settings.model_validate({"openai_api_key": "fake", "openai_model": "fake"})
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "_investigate", investigate)
    result = CliRunner().invoke(cli.app, ["investigate", "checkout is down"])
    assert result.exit_code == exit_code
    assert expected in result.output
