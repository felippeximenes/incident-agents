"""Call MCP tools through a real client."""

from typing import Any

from mcp import Client
from mcp.server import MCPServer
from mcp.types import CallToolResult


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
