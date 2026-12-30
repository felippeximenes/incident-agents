"""Talk to the logs server through a real MCP client, as an agent would."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextResourceContents

from evals.schema import Case, LogEvidence, load_cases
from scripts.generate_data import generate
from scripts.simulation import SERVICES
from servers.logs_server.server import MAX_ENTRIES, create_server

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).parents[2]
CHECKOUT_OUTAGE = {
    "service": "checkout",
    "start": "2026-03-02T14:00:00Z",
    "end": "2026-03-02T14:30:00Z",
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("data")
    generate(directory)
    return directory


@pytest.fixture(scope="module")
def server(data_dir: Path) -> MCPServer:
    return create_server(data_dir / "logs")


async def call(server: MCPServer, tool: str, arguments: dict[str, Any]) -> CallToolResult:
    async with Client(server) as client:
        return await client.call_tool(tool, arguments)


async def call_ok(server: MCPServer, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await call(server, tool, arguments)
    assert not result.is_error, result.content
    assert isinstance(result.structured_content, dict)
    return result.structured_content


async def call_error(server: MCPServer, tool: str, arguments: dict[str, Any]) -> str:
    result = await call(server, tool, arguments)
    assert result.is_error
    return " ".join(block.text for block in result.content if block.type == "text")


async def test_client_discovers_described_read_only_tools(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {"list_services", "error_summary", "search_logs"}
    for tool in tools:
        assert tool.description
        assert tool.annotations is not None and tool.annotations.read_only_hint


async def test_services_are_available_as_tool_and_resource(server: MCPServer) -> None:
    listed = await call_ok(server, "list_services", {})
    assert set(listed["result"]) == set(SERVICES)
    async with Client(server) as client:
        content = (await client.read_resource("logs://services")).contents[0]
    assert isinstance(content, TextResourceContents)
    assert json.loads(content.text) == listed["result"]


async def test_error_summary_groups_messages_that_differ_only_in_numbers(
    server: MCPServer,
) -> None:
    summary = await call_ok(server, "error_summary", CHECKOUT_OUTAGE)
    assert len(summary["groups"]) == 1
    group = summary["groups"][0]
    assert "pool exhausted" in group["example"]
    assert group["count"] == summary["total_errors"] > 50
    assert group["first_seen"].startswith("2026-03-02T14:05")


async def test_search_filters_by_level_text_and_window(server: MCPServer) -> None:
    arguments = {**CHECKOUT_OUTAGE, "level": "ERROR", "query": "POOL EXHAUSTED", "limit": 100}
    result = await call_ok(server, "search_logs", arguments)
    assert result["entries"]
    for entry in result["entries"]:
        assert entry["level"] == "ERROR"
        assert "pool exhausted" in entry["message"]
        assert "2026-03-02T14:00" <= entry["timestamp"] < "2026-03-02T14:30"


async def test_search_says_when_it_left_lines_out(server: MCPServer) -> None:
    result = await call_ok(server, "search_logs", {**CHECKOUT_OUTAGE, "limit": 3})
    assert len(result["entries"]) == 3
    assert result["truncated"] and result["total_matches"] > 3


@pytest.mark.parametrize("case", load_cases(), ids=lambda case: case.id)
async def test_agent_can_reach_the_log_evidence_of_every_case(
    server: MCPServer, case: Case
) -> None:
    for evidence in case.expected_evidence:
        if isinstance(evidence, LogEvidence):
            arguments = {
                "service": evidence.service,
                "start": case.window.start.isoformat(),
                "end": case.window.end.isoformat(),
                "query": evidence.contains,
            }
            result = await call_ok(server, "search_logs", arguments)
            assert result["total_matches"] > 0, evidence


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"service": "chekout"}, "Available: api-gateway, checkout"),
        ({"service": "../../.env"}, "Unknown service"),
        ({"end": "2026-03-02T13:00:00Z"}, "start must be before end"),
        ({"start": "2026-03-02T14:00:00"}, "start"),
        ({"level": "LOUD"}, "level"),
        ({"limit": MAX_ENTRIES + 1}, "limit"),
    ],
)
async def test_invalid_input_gets_a_useful_error(
    server: MCPServer, change: dict[str, Any], expected: str
) -> None:
    assert expected in await call_error(server, "search_logs", {**CHECKOUT_OUTAGE, **change})


async def test_missing_dataset_explains_how_to_create_it(tmp_path: Path) -> None:
    message = await call_error(create_server(tmp_path), "list_services", {})
    assert "scripts.generate_data" in message


async def test_server_works_as_a_separate_process_over_stdio(data_dir: Path) -> None:
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "servers.logs_server"],
        cwd=ROOT,
        env={"INCIDENT_DATA_DIR": str(data_dir)},
    )
    async with Client(parameters) as client:
        result = await client.call_tool("error_summary", CHECKOUT_OUTAGE)
    assert not result.is_error
