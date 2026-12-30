"""The logs MCP server: turns the log store into tools that an agent can discover and call.

Docstrings and field descriptions here are not only documentation. They are sent to the LLM,
which reads them to decide which tool to call and how.
"""

import json
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AwareDatetime, BaseModel, Field

from servers.logs_server.store import ErrorGroup, Level, LogEntry, LogStore

MAX_ENTRIES = 100
MAX_GROUPS = 20
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

Service = Annotated[str, Field(description="Service name, as returned by list_services.")]
Start = Annotated[
    AwareDatetime, Field(description="Start of the window, e.g. 2026-03-02T14:00:00Z.")
]
End = Annotated[AwareDatetime, Field(description="End of the window, not included.")]


class SearchResult(BaseModel):
    total_matches: int
    truncated: bool = Field(description="True when there are more matches than entries.")
    entries: list[LogEntry]


class ErrorSummary(BaseModel):
    total_errors: int
    truncated: bool = Field(description="True when the rarest groups were left out.")
    groups: list[ErrorGroup]


def create_server(log_dir: Path) -> MCPServer:
    store = LogStore(log_dir)
    server = MCPServer(
        "logs-server",
        instructions="Read-only access to ShopLite logs. Start with error_summary, then use "
        "search_logs for details. All times are UTC.",
    )

    def available_services() -> list[str]:
        if not store.services:
            raise ToolError("No logs found. Run: uv run python -m scripts.generate_data")
        return store.services

    def check(service: str, start: AwareDatetime, end: AwareDatetime) -> None:
        """Fail with a message that lets the agent correct its own call."""
        services = available_services()
        if service not in services:
            raise ToolError(f"Unknown service '{service}'. Available: {', '.join(services)}")
        if start >= end:
            raise ToolError("start must be before end")

    @server.tool(annotations=READ_ONLY)
    def list_services() -> list[str]:
        """List the services that have logs."""
        return available_services()

    @server.tool(annotations=READ_ONLY)
    def error_summary(service: Service, start: Start, end: End) -> ErrorSummary:
        """Group the errors of a service by message, with count and first and last time seen.

        Covers ERROR and FATAL only. For warnings, use search_logs with level WARN.
        """
        check(service, start, end)
        groups = store.group_errors(service, start, end)
        return ErrorSummary(
            total_errors=sum(group.count for group in groups),
            truncated=len(groups) > MAX_GROUPS,
            groups=groups[:MAX_GROUPS],
        )

    @server.tool(annotations=READ_ONLY)
    def search_logs(
        service: Service,
        start: Start,
        end: End,
        level: Annotated[Level | None, Field(description="Only this exact level.")] = None,
        query: Annotated[
            str | None, Field(description="Text the message must contain, ignoring case.")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=MAX_ENTRIES)] = 20,
    ) -> SearchResult:
        """Return individual log lines of a service, oldest first.

        If the result is truncated, narrow the window or add a filter.
        """
        check(service, start, end)
        entries = store.find(service, start, end, level, query)
        return SearchResult(
            total_matches=len(entries),
            truncated=len(entries) > limit,
            entries=entries[:limit],
        )

    @server.resource("logs://services", mime_type="application/json")
    def services_resource() -> str:
        """The services that have logs."""
        return json.dumps(store.services)

    return server
