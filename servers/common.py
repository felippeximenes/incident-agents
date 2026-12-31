"""What the MCP servers share: transport, time window parameters, data location, annotations."""

import argparse
import os
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import AwareDatetime, Field

DEFAULT_DATA_DIR = Path(__file__).parents[1] / "data"
NO_DATA = "No data found. Run: uv run python -m scripts.generate_data"
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

Start = Annotated[
    AwareDatetime, Field(description="Start of the window, e.g. 2026-03-02T14:00:00Z.")
]
End = Annotated[AwareDatetime, Field(description="End of the window, not included.")]


def serve(server: MCPServer) -> None:
    """Run over stdio, or over Streamable HTTP with --http. The tools are the same."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", action="store_true", help="serve http://HOST:PORT/mcp")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument(
        "--allowed-host", action="append", default=[], help="another name clients may use"
    )
    options = parser.parse_args()
    if not options.http:
        server.run()
        return
    # Refuse requests addressed to any other name. Otherwise a web page could reach a server on
    # this machine through a domain that points to it (DNS rebinding).
    names = ["127.0.0.1", "localhost", *options.allowed_host]
    server.run(
        "streamable-http",
        host=options.host,
        port=options.port,
        transport_security=TransportSecuritySettings(allowed_hosts=[f"{n}:*" for n in names]),
    )


def data_dir() -> Path:
    return Path(os.environ.get("INCIDENT_DATA_DIR", DEFAULT_DATA_DIR))


def check_window(start: AwareDatetime, end: AwareDatetime) -> None:
    if start >= end:
        raise ToolError("start must be before end")


def check_known(kind: str, value: str, available: list[str]) -> None:
    """Fail with a message that lets the agent correct its own call."""
    if value not in available:
        raise ToolError(f"Unknown {kind} '{value}'. Available: {', '.join(available)}")
