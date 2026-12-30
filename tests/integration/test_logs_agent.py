"""The Logs Agent with a fake LLM, but with the real MCP client, server and dataset."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fakes import USAGE, ScriptedLLM, answers, calls

from incident_agents.agents import base
from incident_agents.agents.base import investigate
from incident_agents.agents.logs import LOGS
from incident_agents.llm.base import LLMError, ToolCall, ToolResult, UserMessage
from incident_agents.mcp_client import toolbox as toolbox_module
from incident_agents.mcp_client.toolbox import Toolbox, connect
from servers.logs_server.server import create_server

pytestmark = pytest.mark.anyio

INCIDENT = "Checkout has been returning error 500 since 14:05 UTC on 2026-03-02."
WINDOW = {"start": "2026-03-02T14:00:00Z", "end": "2026-03-02T14:30:00Z"}
SUMMARY = calls("error_summary", service="checkout", **WINDOW)
REAL_EXCERPT = "could not acquire database connection: pool exhausted"


def finding(excerpt: str = REAL_EXCERPT, confidence: float = 0.9) -> str:
    return json.dumps(
        {
            "hypothesis": "The connection pool is exhausted",
            "confidence": confidence,
            "evidence": [
                {
                    "source": "logs:checkout",
                    "excerpt": excerpt,
                    "timestamp": "2026-03-02T14:05:06Z",
                }
            ],
            "open_questions": [],
        }
    )


@pytest.fixture
async def toolbox(data_dir: Path) -> AsyncIterator[Toolbox]:
    async with connect(create_server(data_dir / "logs")) as connected:
        yield connected


async def test_tools_are_discovered_from_the_server(toolbox: Toolbox) -> None:
    tools = {tool.name: tool for tool in toolbox.tools}
    assert set(tools) == {"list_services", "error_summary", "search_logs"}
    assert tools["search_logs"].parameters["required"] == ["service", "start", "end"]


async def test_agent_reads_logs_and_returns_a_valid_finding(toolbox: Toolbox) -> None:
    llm = ScriptedLLM(SUMMARY, answers(finding()))
    result = await investigate(LOGS, llm, toolbox, INCIDENT)
    assert result.failure is None
    assert result.output is not None
    assert result.output.confidence == 0.9
    assert result.usage == USAGE + USAGE
    # The second request carried the real server answer back to the model.
    tool_result = llm.requests[1][0][-1]
    assert isinstance(tool_result, ToolResult)
    assert "pool exhausted" in tool_result.text


async def test_agent_can_recover_from_a_wrong_tool_call(toolbox: Toolbox) -> None:
    wrong = calls("error_summary", service="chekout", **WINDOW)
    llm = ScriptedLLM(wrong, SUMMARY, answers(finding()))
    result = await investigate(LOGS, llm, toolbox, INCIDENT)
    assert [step.outcome.is_error for step in result.steps] == [True, False]
    assert "Available: api-gateway" in result.steps[0].outcome.text
    assert result.output is not None


@pytest.mark.parametrize(
    "bad_answer",
    ["not json", finding(confidence=7), finding(excerpt="database is on fire")],
    ids=["not-json", "out-of-range", "invented-evidence"],
)
async def test_invalid_answer_gets_exactly_one_correction(
    toolbox: Toolbox, bad_answer: str
) -> None:
    llm = ScriptedLLM(SUMMARY, answers(bad_answer), answers(finding()))
    result = await investigate(LOGS, llm, toolbox, INCIDENT)
    assert result.output is not None

    llm = ScriptedLLM(SUMMARY, answers(bad_answer), answers(bad_answer))
    result = await investigate(LOGS, llm, toolbox, INCIDENT)
    assert result.output is None
    assert result.failure is not None and "after one correction" in result.failure


async def test_round_limit_forces_a_conclusion(
    toolbox: Toolbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(base, "MAX_ROUNDS", 2)
    llm = ScriptedLLM(SUMMARY, SUMMARY, answers(finding()))
    result = await investigate(LOGS, llm, toolbox, INCIDENT)
    messages, tools = llm.requests[-1]
    assert tools == []
    assert isinstance(messages[-1], UserMessage)
    assert result.output is not None and len(result.steps) == 2


async def test_llm_failure_is_reported_with_the_steps_already_done(toolbox: Toolbox) -> None:
    result = await investigate(LOGS, ScriptedLLM(SUMMARY, LLMError("down")), toolbox, INCIDENT)
    assert (result.output, result.failure, len(result.steps)) == (None, "down", 1)


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("delete_logs", "{}", "Unknown tool"),
        ("list_services", "{oops", "not valid JSON"),
        ("list_services", "[]", "must be a JSON object"),
    ],
)
async def test_bad_calls_come_back_as_text(
    toolbox: Toolbox, name: str, arguments: str, expected: str
) -> None:
    outcome = await toolbox.call(ToolCall(id="1", name=name, arguments=arguments))
    assert outcome.is_error and expected in outcome.text


async def test_long_results_are_cut_and_say_so(
    toolbox: Toolbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(toolbox_module, "MAX_RESULT_CHARS", 20)
    outcome = await toolbox.call(ToolCall(id="1", name="list_services", arguments="{}"))
    assert "characters left out" in outcome.text
