"""The knowledge MCP server: search runbooks and postmortems by meaning."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

import psycopg
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from incident_agents.llm.base import LLMError
from servers.common import READ_ONLY
from servers.knowledge_server.documents import DocType, Document
from servers.knowledge_server.store import KnowledgeStore, SearchHit

MAX_RESULTS = 10


class SearchResults(BaseModel):
    results: list[SearchHit]


@contextmanager
def explained_errors() -> Iterator[None]:
    """Say how to fix the setup instead of showing a database error to the agent."""
    try:
        yield
    except psycopg.errors.UndefinedTable as error:
        raise ToolError(
            "The knowledge base is empty. Run: uv run python -m scripts.ingest_knowledge"
        ) from error
    except psycopg.OperationalError as error:
        raise ToolError("Postgres is not reachable. Run: docker compose up -d postgres") from error
    except LLMError as error:
        raise ToolError(f"Could not embed the query. {error}") from error


def create_server(store: KnowledgeStore) -> MCPServer:
    server = MCPServer(
        "knowledge-server",
        instructions="Runbooks (how to solve a problem) and postmortems (past incidents) of "
        "ShopLite. Always cite doc_id and date.",
    )

    @server.tool(annotations=READ_ONLY)
    def search_knowledge(
        query: Annotated[
            str,
            Field(
                min_length=1,
                max_length=500,
                description="The problem in words, e.g. the symptom and the error message.",
            ),
        ],
        k: Annotated[int, Field(ge=1, le=MAX_RESULTS, description="Documents to return.")] = 5,
        doc_type: Annotated[DocType | None, Field(description="Only this type.")] = None,
    ) -> SearchResults:
        """Find documents by meaning, best match first, with the closest section of each.

        Something is always returned, even when nothing is relevant, so check the score and the
        content. Documents can be outdated: when two disagree, trust the most recent date.
        """
        with explained_errors():
            return SearchResults(results=store.search(query, k, doc_type))

    @server.tool(annotations=READ_ONLY)
    def get_document(
        doc_id: Annotated[str, Field(description="A doc_id returned by search_knowledge.")],
    ) -> Document:
        """Return a whole document. Use it to read the steps before recommending them."""
        with explained_errors():
            document = store.get(doc_id)
        if document is None:
            raise ToolError(f"Unknown document '{doc_id}'. Use search_knowledge to find one")
        return document

    return server
