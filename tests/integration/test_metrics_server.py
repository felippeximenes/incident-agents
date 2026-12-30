"""Talk to the metrics server through a real MCP client."""

import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp_helpers import call_error, call_ok

from evals.schema import Case, MetricEvidence, load_cases
from scripts.simulation import BASELINE
from servers.metrics_server.server import create_server
from servers.metrics_server.store import MetricStore

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).parents[2]
POOL = {
    "service": "checkout",
    "metric": "db_connections_active",
    "start": "2026-03-02T13:35:00Z",
    "end": "2026-03-02T14:35:00Z",
}


@pytest.fixture(scope="module")
def server(data_dir: Path) -> MCPServer:
    return create_server(data_dir / "metrics.db")


async def test_client_discovers_described_read_only_tools(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {"list_metrics", "get_metric", "detect_anomalies"}
    for tool in tools:
        assert tool.description
        assert tool.annotations is not None and tool.annotations.read_only_hint


async def test_lists_the_metrics_of_each_service(server: MCPServer) -> None:
    for service, metrics in BASELINE.items():
        listed = await call_ok(server, "list_metrics", {"service": service})
        assert set(listed["result"]) == set(metrics)


async def test_get_metric_shows_connections_climbing(server: MCPServer) -> None:
    series = await call_ok(server, "get_metric", {**POOL, "step_minutes": 10})
    buckets = series["buckets"]
    assert len(buckets) == 6
    assert buckets[0]["average"] < 25
    assert buckets[-1]["average"] > 48
    assert buckets[0]["minimum"] <= buckets[0]["average"] <= buckets[0]["maximum"]


async def test_window_accepts_other_time_zones(server: MCPServer) -> None:
    brazil = {"start": "2026-03-02T10:35:00-03:00", "end": "2026-03-02T11:35:00-03:00"}
    local = await call_ok(server, "get_metric", {**POOL, **brazil})
    utc = await call_ok(server, "get_metric", POOL)
    assert [b["average"] for b in local["buckets"]] == [b["average"] for b in utc["buckets"]]


@pytest.mark.parametrize("case", load_cases(), ids=lambda case: case.id)
async def test_metric_evidence_of_every_case_is_an_anomaly(server: MCPServer, case: Case) -> None:
    for evidence in case.expected_evidence:
        if isinstance(evidence, MetricEvidence):
            arguments = {
                "service": evidence.service,
                "metric": evidence.metric,
                "start": case.window.start.isoformat(),
                "end": case.window.end.isoformat(),
            }
            report = await call_ok(server, "detect_anomalies", arguments)
            peaks = [a["peak"] for a in report["anomalies"] if a["direction"] == "above"]
            assert peaks and max(peaks) >= evidence.reaches, evidence


async def test_healthy_period_has_no_anomalies(server: MCPServer) -> None:
    healthy = {"start": "2026-03-02T12:20:00Z", "end": "2026-03-02T13:30:00Z"}
    for service, metrics in BASELINE.items():
        for metric in metrics:
            arguments = {"service": service, "metric": metric, **healthy}
            report = await call_ok(server, "detect_anomalies", arguments)
            assert report["anomalies"] == [], (service, metric)


async def test_a_drop_is_an_anomaly_too(server: MCPServer) -> None:
    arguments = {
        "service": "payments",
        "metric": "request_rate_per_min",
        "start": "2026-03-04T16:00:00Z",
        "end": "2026-03-04T17:00:00Z",
    }
    report = await call_ok(server, "detect_anomalies", arguments)
    assert report["anomalies"][0]["direction"] == "below"
    assert report["anomalies"][0]["start"].startswith("2026-03-04T16:20")


@pytest.mark.parametrize(
    ("tool", "change", "expected"),
    [
        ("get_metric", {"service": "chekout"}, "Available: api-gateway, checkout"),
        ("get_metric", {"metric": "coffee"}, "Unknown metric"),
        ("get_metric", {"end": "2026-03-02T13:00:00Z"}, "start must be before end"),
        ("get_metric", {"end": "2026-03-04T13:00:00Z"}, "larger step_minutes"),
        ("get_metric", {"step_minutes": 0}, "step_minutes"),
        (
            "get_metric",
            {"start": "2025-01-01T00:00:00Z", "end": "2025-01-01T01:00:00Z"},
            "Check the date",
        ),
        ("detect_anomalies", {"start": "2026-03-02T11:06:00Z"}, "Not enough data before"),
    ],
)
async def test_invalid_input_gets_a_useful_error(
    server: MCPServer, tool: str, change: dict[str, Any], expected: str
) -> None:
    assert expected in await call_error(server, tool, {**POOL, **change})


async def test_missing_dataset_explains_how_to_create_it(tmp_path: Path) -> None:
    server = create_server(tmp_path / "metrics.db")
    message = await call_error(server, "list_metrics", {"service": "checkout"})
    assert "scripts.generate_data" in message
    assert not (tmp_path / "metrics.db").exists()


async def test_database_is_opened_read_only(data_dir: Path) -> None:
    store = MetricStore(data_dir / "metrics.db")
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        store._query("DELETE FROM metrics")


async def test_server_works_as_a_separate_process_over_stdio(data_dir: Path) -> None:
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "servers.metrics_server"],
        cwd=ROOT,
        env={"INCIDENT_DATA_DIR": str(data_dir)},
    )
    async with Client(parameters) as client:
        result = await client.call_tool("detect_anomalies", POOL)
    assert not result.is_error
