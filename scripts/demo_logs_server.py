"""See an MCP conversation: uv run python -m scripts.demo_logs_server

Plays the part of the future Logs Agent. It starts the server as a separate program, asks what
it offers, and investigates the first incident. The questions are fixed; no LLM is involved.
"""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

SERVER = StdioServerParameters(
    command=sys.executable,
    args=["-m", "servers.logs_server"],
    cwd=Path(__file__).parents[1],
)
WINDOW = {"start": "2026-03-02T14:00:00Z", "end": "2026-03-02T14:30:00Z"}


async def ask(client: Client, tool: str, arguments: dict[str, Any]) -> None:
    print(f"\nCLIENT > {tool} {json.dumps(arguments)}")
    result = await client.call_tool(tool, arguments)
    if result.is_error:
        print("SERVER < error:", *(block.text for block in result.content if block.type == "text"))
    else:
        print("SERVER <", json.dumps(result.structured_content, indent=2))


async def main() -> None:
    async with Client(SERVER) as client:
        print("CLIENT > What tools do you have?")
        for tool in (await client.list_tools()).tools:
            print(f"SERVER < {tool.name}: {(tool.description or '').splitlines()[0]}")
        await ask(client, "error_summary", {"service": "checkout", **WINDOW})
        await ask(
            client,
            "search_logs",
            {"service": "checkout", **WINDOW, "query": "not returned to pool", "limit": 2},
        )
        await ask(client, "error_summary", {"service": "chekout", **WINDOW})


if __name__ == "__main__":
    asyncio.run(main())
