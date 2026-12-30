"""The whole team with a fake LLM, but with real MCP servers for logs and metrics."""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
from fakes import Reply, TeamLLM, answers, calls
from mcp.server import MCPServer

from incident_agents.agents.base import investigate
from incident_agents.llm.base import LLMError, Usage, UserMessage
from incident_agents.observability.trace import read_trace
from incident_agents.observability.view import render
from incident_agents.orchestrator import runner
from incident_agents.orchestrator.report import to_markdown
from incident_agents.orchestrator.runner import InvestigationError, Orchestrator
from incident_agents.state import AgentName, InvestigationState
from servers.logs_server.server import create_server as create_logs_server
from servers.metrics_server.server import create_server as create_metrics_server

pytestmark = pytest.mark.anyio

INCIDENT = "Checkout has been returning error 500 since 14:05 UTC on 2026-03-02."
WINDOW = {"start": "2026-03-02T13:35:00Z", "end": "2026-03-02T14:35:00Z"}
RUNBOOK = {"doc_id": "runbook-pool", "date": "2025-11-18", "content": "Stop the job."}


def task(agent: str, needs_findings: bool = False) -> dict[str, object]:
    return {
        "agent": agent,
        "question": f"Ask {agent}",
        "needs_findings": needs_findings,
    }


def finding(source: str, excerpt: str, timestamp: str | None) -> Reply:
    evidence = {"source": source, "excerpt": excerpt, "timestamp": timestamp}
    return answers(
        {
            "hypothesis": f"Seen by {source}",
            "confidence": 0.8,
            "evidence": [evidence],
            "open_questions": [],
        }
    )


def conclusion(**changes: object) -> Reply:
    return answers(
        {
            "root_cause": "The sweep job leaks connections",
            "confidence": 0.9,
            "reasoning": "It adds up",
            "evidence_ids": ["E1", "E2", "E1"],
            "actions": [{"action": "Stop the job", "doc_id": "runbook-pool"}],
            "unconfirmed": ["Why the job leaks"],
            **changes,
        }
    )


def scripts(**changes: list[Reply]) -> dict[str, list[Reply]]:
    """A complete, successful investigation. Each test changes one role."""
    plan = [task("logs"), task("metrics"), task("knowledge", needs_findings=True)]
    script: dict[str, list[Reply]] = {
        "Plan": [answers({"language": "English", "reasoning": "Look at both", "tasks": plan})],
        "logs": [
            calls("error_summary", service="checkout", **WINDOW),
            finding("logs:checkout", "pool exhausted", "2026-03-02T14:05:06Z"),
        ],
        "metrics": [
            calls("detect_anomalies", service="checkout", metric="db_connections_active", **WINDOW),
            finding("metrics:checkout", "connections reached 50", "2026-03-02T13:44:00Z"),
        ],
        "knowledge": [
            calls("get_document", doc_id="runbook-pool"),
            finding("knowledge:runbook-pool", "Stop the job.", None),
        ],
        "Review": [answers({"reasoning": "Good enough", "follow_ups": []})],
        "Conclusion": [conclusion()],
    }
    return script | changes


@pytest.fixture
def servers(data_dir: Path) -> dict[AgentName, MCPServer]:
    knowledge = MCPServer("fake-knowledge")

    @knowledge.tool()
    def get_document(doc_id: str) -> dict[str, Any]:
        """Return the only document."""
        return RUNBOOK

    return {
        "logs": create_logs_server(data_dir / "logs"),
        "metrics": create_metrics_server(data_dir / "metrics.db"),
        "knowledge": knowledge,
    }


def saved(runs: Path, run_id: str) -> InvestigationState:
    path = runs / run_id / "state.json"
    return InvestigationState.model_validate_json(path.read_text(encoding="utf-8"))


async def test_team_produces_a_complete_report(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    llm = TeamLLM(scripts())
    state = await Orchestrator(llm, servers, tmp_path).start(INCIDENT)
    report = state.report
    assert report is not None
    assert report.root_cause == "The sweep job leaks connections"
    assert [e.excerpt for e in report.evidence] == ["pool exhausted", "connections reached 50"]
    # The timeline is sorted by time, so the metric comes before the first error.
    assert [e.source for e in report.timeline] == ["metrics:checkout", "logs:checkout"]
    assert report.actions[0].doc_date == "2025-11-18"
    assert report.gaps == []
    assert saved(tmp_path, state.id) == state
    assert state.usage.input_tokens == 900
    markdown = (tmp_path / state.id / "report.md").read_text(encoding="utf-8")
    assert markdown == to_markdown(report)
    assert "Stop the job (runbook-pool, 2025-11-18)" in markdown


async def test_only_dependent_agents_see_the_findings(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    llm = TeamLLM(scripts())
    await Orchestrator(llm, servers, tmp_path).start(INCIDENT)

    def first_message(role: str) -> str:
        message = llm.roles[role].requests[0][0][0]
        assert isinstance(message, UserMessage)
        return message.text

    assert "pool exhausted" in first_message("knowledge")
    for role in ("logs", "knowledge", "Review", "Conclusion"):
        assert "Write in English." in first_message(role)
    assert "What the team knows" not in first_message("logs")
    assert "What the team knows" not in first_message("metrics")


async def test_independent_agents_run_in_parallel(
    servers: dict[AgentName, MCPServer], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[str] = []
    both_started = asyncio.Event()

    async def wait_for_the_other(specialist: Any, *args: Any) -> Any:  # noqa: ANN401
        if specialist.name != "knowledge":
            started.append(specialist.name)
            if len(started) == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=10)
        return await investigate(specialist, *args)

    monkeypatch.setattr(runner, "investigate", wait_for_the_other)
    state = await Orchestrator(TeamLLM(scripts()), servers, tmp_path).start(INCIDENT)
    assert state.report is not None and state.report.gaps == []


async def test_weak_findings_get_one_more_round(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    first = scripts()["logs"]
    follow_up = answers({"reasoning": "Who leaks?", "follow_ups": [task("logs")]})
    llm = TeamLLM(scripts(Review=[follow_up], logs=[*first, *first]))
    state = await Orchestrator(llm, servers, tmp_path).start(INCIDENT)
    assert [(a.round, a.task.agent) for a in state.assignments] == [
        (1, "logs"),
        (1, "metrics"),
        (1, "knowledge"),
        (2, "logs"),
    ]
    assert state.report is not None


async def test_a_failed_agent_becomes_a_gap_in_the_report(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    llm = TeamLLM(scripts(metrics=[LLMError("down")], Conclusion=[conclusion(evidence_ids=["E1"])]))
    state = await Orchestrator(llm, servers, tmp_path).start(INCIDENT)
    assert state.report is not None
    assert state.report.gaps == ["metrics: down"]
    assert "## Not analyzed\n\n- metrics: down" in to_markdown(state.report)


async def test_a_broken_server_does_not_stop_the_others(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    del servers["metrics"]
    llm = TeamLLM(scripts(Conclusion=[conclusion(evidence_ids=["E1"])]))
    state = await Orchestrator(llm, servers, tmp_path).start(INCIDENT)
    assert state.report is not None
    assert state.report.gaps == ["metrics: Unexpected KeyError"]


async def test_spent_budget_stops_agents_but_not_the_report(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    nothing = conclusion(root_cause=None, confidence=0.1, evidence_ids=[], actions=[])
    llm = TeamLLM(scripts(Conclusion=[nothing]))
    state = await Orchestrator(llm, servers, tmp_path, token_budget=1).start(INCIDENT)
    assert state.report is not None
    assert state.report.root_cause is None
    assert len(state.report.gaps) == 3
    assert "budget" in state.report.gaps[0]


@pytest.mark.parametrize(
    "bad",
    [
        {"evidence_ids": ["E99"]},
        {"evidence_ids": []},
        {"actions": [{"action": "Pray", "doc_id": "runbook-that-does-not-exist"}]},
        {"root_cause": None, "confidence": 0.9},
        {"confidence": 0.2},
    ],
)
async def test_inconsistent_conclusion_is_sent_back(
    servers: dict[AgentName, MCPServer], tmp_path: Path, bad: dict[str, object]
) -> None:
    llm = TeamLLM(scripts(Conclusion=[conclusion(**bad), conclusion()]))
    state = await Orchestrator(llm, servers, tmp_path).start(INCIDENT)
    assert state.report is not None and state.report.confidence == 0.9


async def test_resume_keeps_finished_work_and_retries_failures(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    broken = TeamLLM(scripts(metrics=[LLMError("down")], Conclusion=[LLMError("down")]))
    with pytest.raises(InvestigationError, match="down"):
        await Orchestrator(broken, servers, tmp_path).start(INCIDENT)
    [run_id] = os.listdir(tmp_path)
    assert saved(tmp_path, run_id).failure == "down"

    # Any other role would fail here, because it has no script left.
    rest: dict[str, list[Reply]] = {
        "metrics": scripts()["metrics"],
        "Conclusion": [conclusion()],
    }
    state = await Orchestrator(TeamLLM(rest), servers, tmp_path).resume(run_id)
    assert state.report is not None and state.report.gaps == []
    assert state.failure is None

    # A finished investigation is returned as it is, without calling the LLM.
    assert await Orchestrator(TeamLLM({}), servers, tmp_path).resume(run_id) == state


async def test_resume_of_an_unknown_run_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(InvestigationError, match="no investigation"):
        await Orchestrator(TeamLLM({}), {}, tmp_path).resume("../../secrets")


def test_state_never_contains_provider_items() -> None:
    schema = json.dumps(InvestigationState.model_json_schema())
    assert "provider_items" not in schema


def shown(runs: Path, run_id: str) -> str:
    return render(read_trace(runs / run_id / "trace.jsonl"))


async def test_trace_explains_the_conclusion(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    state = await Orchestrator(TeamLLM(scripts()), servers, tmp_path).start(INCIDENT)
    spans = read_trace(tmp_path / state.id / "trace.jsonl")
    # The trace and the state count the same tokens, by different paths.
    assert sum((s.usage for s in spans if s.usage), Usage()) == state.usage
    text = shown(tmp_path, state.id)
    for expected in (
        INCIDENT,
        "why: Look at both",
        "question: Ask logs",
        "model: asks for error_summary x1",
        'tool error_summary {"service": "checkout"',
        "answer (80%): Seen by logs:checkout",
        "CONCLUSION (90%): The sweep job leaks connections",
        "evidence from logs (round 1): pool exhausted",
        "evidence from metrics (round 1): connections reached 50",
        "not confirmed: Why the job leaks",
        "9 model calls, 3 tool calls (0 failed), 900 tokens in, 90 out, US$ 0.0001",
    ):
        assert expected in text


async def test_trace_shows_rejected_answers_and_failures(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    invented = finding("logs:checkout", "aliens did it", None)
    failing = scripts(
        logs=[calls("no_such_tool"), invented, invented],
        Conclusion=[conclusion(evidence_ids=["E1"])],
    )
    state = await Orchestrator(TeamLLM(failing), servers, tmp_path).start(INCIDENT)
    text = shown(tmp_path, state.id)
    assert "tool no_such_tool {}" in text and "(1 failed)" in text
    assert "PROBLEM: These excerpts are not in any tool result" in text
    assert "FAILED: Invalid answer after one correction" in text
    assert "not analyzed: logs" in text


async def test_resumed_investigation_keeps_the_first_trace(
    servers: dict[AgentName, MCPServer], tmp_path: Path
) -> None:
    broken = TeamLLM(scripts(Conclusion=[LLMError("down")]))
    with pytest.raises(InvestigationError):
        await Orchestrator(broken, servers, tmp_path).start(INCIDENT)
    [run_id] = os.listdir(tmp_path)
    assert "STOPPED: InvestigationError" in shown(tmp_path, run_id)
    llm = TeamLLM({"Conclusion": [conclusion()]})
    await Orchestrator(llm, servers, tmp_path).resume(run_id)
    text = shown(tmp_path, run_id)
    assert text.count(f"INVESTIGATION {run_id}") == 2
    assert text.index("STOPPED") < text.index("CONCLUSION (90%)")
