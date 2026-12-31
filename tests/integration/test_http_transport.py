"""The same servers over Streamable HTTP, each in its own process, as in Docker."""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from incident_agents.llm.base import ToolCall
from incident_agents.mcp_client.toolbox import connect

ROOT = Path(__file__).parents[2]
START_TIMEOUT_S = 60


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


@pytest.fixture(scope="module", params=["logs", "metrics"])
def server(request: pytest.FixtureRequest, data_dir: Path) -> Iterator[tuple[str, int]]:
    port = free_port()
    module = f"servers.{request.param}_server"
    process = subprocess.Popen(
        [sys.executable, "-m", module, "--http", "--port", str(port)]
        + ["--allowed-host", "a-service"],
        cwd=ROOT,
        env={**os.environ, "INCIDENT_DATA_DIR": str(data_dir)},
    )
    try:
        deadline = time.monotonic() + START_TIMEOUT_S
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
                break
            except OSError:
                assert process.poll() is None, "The server stopped"
                assert time.monotonic() < deadline, "The server did not start"
                time.sleep(0.1)
        yield request.param, port
    finally:
        process.terminate()
        process.wait()


@pytest.mark.anyio
async def test_an_agent_uses_the_tools_over_http(server: tuple[str, int]) -> None:
    name, port = server
    tool, arguments, expected = {
        "logs": ("list_services", "{}", "checkout"),
        "metrics": ("list_metrics", '{"service": "checkout"}', "error_rate_percent"),
    }[name]
    async with connect(f"http://127.0.0.1:{port}/mcp") as toolbox:
        outcome = await toolbox.call(ToolCall(id="1", name=tool, arguments=arguments))
        mistake = await toolbox.call(ToolCall(id="2", name=tool, arguments='{"service": 1}'))
    assert not outcome.is_error
    assert expected in outcome.text
    # A tool error is an answer for the model, not a broken connection.
    assert mistake.is_error is (name == "metrics")


@pytest.mark.parametrize(
    ("host", "refused"), [("a-service", False), ("localhost", False), ("evil.example", True)]
)
def test_only_known_host_names_are_accepted(
    server: tuple[str, int], host: str, refused: bool
) -> None:
    _, port = server
    answer = httpx2.post(
        f"http://127.0.0.1:{port}/mcp", json={}, headers={"Host": f"{host}:{port}"}
    )
    assert (answer.status_code == 421) is refused
