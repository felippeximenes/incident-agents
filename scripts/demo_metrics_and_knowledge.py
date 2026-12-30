"""Ask the two other servers about the first incident.

uv run python -m scripts.demo_metrics_and_knowledge

Needs Postgres running and the documents ingested. The questions are fixed; no LLM is involved,
but the search embeds its query with OpenAI (a few tokens).
"""

import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from scripts.demo_logs_server import ask

WINDOW = {"start": "2026-03-02T13:35:00Z", "end": "2026-03-02T14:35:00Z"}


def server(name: str) -> StdioServerParameters:
    root = Path(__file__).parents[1]
    return StdioServerParameters(command=sys.executable, args=["-m", f"servers.{name}"], cwd=root)


async def main() -> None:
    async with Client(server("metrics_server")) as client:
        for metric in ("db_connections_active", "request_rate_per_min"):
            await ask(
                client, "detect_anomalies", {"service": "checkout", "metric": metric, **WINDOW}
            )
    async with Client(server("knowledge_server")) as client:
        query = "checkout error 500, database connection pool exhausted"
        await ask(client, "search_knowledge", {"query": query, "k": 3})


if __name__ == "__main__":
    asyncio.run(main())
