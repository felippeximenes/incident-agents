"""Bridge between MCP and tool calling: discovers a server's tools and runs the model's calls."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import Client, MCPError, StdioServerParameters
from mcp.server import MCPServer
from mcp.types import CallToolResult

from incident_agents.llm.base import ToolCall, ToolSpec
from incident_agents.state import ToolOutcome

CALL_TIMEOUT_S = 30
MAX_RESULT_CHARS = 20_000

# A URL means Streamable HTTP. An MCPServer runs in this process, for tests.
Server = MCPServer | StdioServerParameters | str


class Toolbox:
    """The tools of one server. An agent gets one toolbox, so it cannot reach other servers."""

    def __init__(self, client: Client, tools: list[ToolSpec]) -> None:
        self._client = client
        self.tools = tools

    async def call(self, call: ToolCall) -> ToolOutcome:
        """Run a call. Failures come back as text, so the model can read them and try again."""
        if call.name not in {tool.name for tool in self.tools}:
            return ToolOutcome(text=f"Unknown tool: {call.name}", is_error=True)
        try:
            arguments = json.loads(call.arguments)
        except json.JSONDecodeError as error:
            return ToolOutcome(text=f"Arguments are not valid JSON: {error}", is_error=True)
        if not isinstance(arguments, dict):
            return ToolOutcome(text="Arguments must be a JSON object", is_error=True)
        try:
            async with asyncio.timeout(CALL_TIMEOUT_S):
                result = await self._client.call_tool(call.name, arguments)
        except TimeoutError:
            text = f"{call.name} did not answer within {CALL_TIMEOUT_S} seconds"
            return ToolOutcome(text=text, is_error=True)
        except MCPError as error:
            return ToolOutcome(text=f"MCP error: {error}", is_error=True)
        return ToolOutcome(text=_shorten(_to_text(result)), is_error=bool(result.is_error))


@asynccontextmanager
async def connect(server: Server) -> AsyncIterator[Toolbox]:
    async with Client(server) as client:
        listed = await client.list_tools()
        yield Toolbox(
            client,
            [
                ToolSpec(
                    name=tool.name,
                    description=tool.description or "",
                    parameters=tool.input_schema,
                )
                for tool in listed.tools
            ],
        )


def _to_text(result: CallToolResult) -> str:
    if result.structured_content is not None:
        return json.dumps(result.structured_content, ensure_ascii=False)
    return "\n".join(block.text for block in result.content if block.type == "text")


def _shorten(text: str) -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    cut = len(text) - MAX_RESULT_CHARS
    return f"{text[:MAX_RESULT_CHARS]}\n[cut: {cut} characters left out, narrow the search]"
