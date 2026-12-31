"""Talk to the knowledge server through a real MCP client, with a real Postgres.

The embeddings are real too, but recorded, so there is no network access and no cost.
"""

import json
import os
import sys
from pathlib import Path

import psycopg
import pytest
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp_helpers import call_error, call_ok

from evals.schema import Case, KnowledgeEvidence, load_cases
from incident_agents.config import ConfigError, load_database_settings
from incident_agents.llm.base import LLMError
from scripts.record_embeddings import EMBEDDINGS_FILE, QUERIES_FILE, key_of
from servers.knowledge_server.documents import load_documents, split
from servers.knowledge_server.server import create_server
from servers.knowledge_server.setup import to_conninfo
from servers.knowledge_server.store import KnowledgeStore

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).parents[2]
QUERIES: dict[str, str] = json.loads(QUERIES_FILE.read_text(encoding="utf-8"))
FIRST_FIVE_CASES = load_cases()[:5]


class RecordedEmbedder:
    def __init__(self) -> None:
        self._vectors = json.loads(EMBEDDINGS_FILE.read_text(encoding="utf-8"))

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            return [self._vectors[key_of(text)] for text in texts]
        except KeyError as error:
            command = "uv run python -m scripts.record_embeddings"
            raise LLMError(f"Text without a recorded embedding. Run: {command}") from error


@pytest.fixture(scope="module")
def conninfo() -> str:
    """A schema of its own, so the tests never touch the ingested knowledge base."""
    try:
        settings = load_database_settings()
        with psycopg.connect(to_conninfo(settings), connect_timeout=3) as connection:
            connection.execute("DROP SCHEMA IF EXISTS knowledge_test CASCADE")
            connection.execute("CREATE SCHEMA knowledge_test")
    except (ConfigError, psycopg.OperationalError) as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Postgres is not available: {type(error).__name__}")
    return to_conninfo(settings, options="-c search_path=knowledge_test,public")


@pytest.fixture(scope="module")
def store(conninfo: str) -> KnowledgeStore:
    store = KnowledgeStore(conninfo, RecordedEmbedder())
    store.ingest(load_documents())
    return store


@pytest.fixture(scope="module")
def server(store: KnowledgeStore) -> MCPServer:
    return create_server(store)


def test_a_loaded_base_is_not_loaded_and_paid_again(store: KnowledgeStore) -> None:
    assert not store.is_empty()
    without_tables = to_conninfo(load_database_settings(), options="-c search_path=no_such_schema")
    assert KnowledgeStore(without_tables, RecordedEmbedder()).is_empty()


async def test_client_discovers_described_read_only_tools(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {"search_knowledge", "get_document"}
    for tool in tools:
        assert tool.description
        assert tool.annotations is not None and tool.annotations.read_only_hint


@pytest.mark.parametrize("case", FIRST_FIVE_CASES, ids=lambda case: case.id)
async def test_search_finds_the_right_runbook(server: MCPServer, case: Case) -> None:
    expected = [e.doc_id for e in case.expected_evidence if isinstance(e, KnowledgeEvidence)]
    found = await call_ok(server, "search_knowledge", {"query": QUERIES[case.id], "k": 3})
    assert expected and set(expected) <= {hit["doc_id"] for hit in found["results"]}


async def test_search_works_across_languages(server: MCPServer) -> None:
    found = await call_ok(server, "search_knowledge", {"query": QUERIES["portuguese"], "k": 3})
    assert "runbook-postgres-disk-full" in [hit["doc_id"] for hit in found["results"]]


async def test_results_are_ordered_cited_and_one_per_document(server: MCPServer) -> None:
    query = QUERIES["01_db_pool_exhausted"]
    hits = (await call_ok(server, "search_knowledge", {"query": query, "k": 10}))["results"]
    assert len({hit["doc_id"] for hit in hits}) == len(hits) == 10
    assert [hit["score"] for hit in hits] == sorted((hit["score"] for hit in hits), reverse=True)
    # Both versions of the guide show up, and only the date tells which one to trust.
    dates = {hit["doc_id"]: hit["date"] for hit in hits}
    assert dates["runbook-checkout-database-errors"] == "2023-02-09"
    assert dates["runbook-db-connection-pool"] == "2025-11-18"


async def test_unrelated_query_gets_low_scores(server: MCPServer) -> None:
    related = {"query": QUERIES["01_db_pool_exhausted"], "k": 1}
    unrelated = {"query": QUERIES["unrelated"], "k": 1}
    high = (await call_ok(server, "search_knowledge", related))["results"][0]["score"]
    low = (await call_ok(server, "search_knowledge", unrelated))["results"][0]["score"]
    assert low < 0.2 < high


async def test_filter_by_type(server: MCPServer) -> None:
    arguments = {"query": QUERIES["05_shipping_api_timeout"], "doc_type": "postmortem"}
    hits = (await call_ok(server, "search_knowledge", arguments))["results"]
    assert {hit["type"] for hit in hits} == {"postmortem"}


async def test_get_document_returns_the_whole_text(server: MCPServer) -> None:
    document = await call_ok(server, "get_document", {"doc_id": "runbook-db-connection-pool"})
    for heading in ("## Symptoms", "## Diagnosis", "## Actions"):
        assert heading in document["content"]
    message = await call_error(server, "get_document", {"doc_id": "'; DROP TABLE chunks; --"})
    assert "Unknown document" in message


async def test_ingesting_twice_does_not_duplicate(store: KnowledgeStore, conninfo: str) -> None:
    chunks = store.ingest(load_documents())
    with psycopg.connect(conninfo) as connection:
        row = connection.execute("SELECT count(*) FROM chunks").fetchone()
    assert row == (chunks,)
    assert chunks == sum(len(split(document)) for document in load_documents())


def test_ingesting_in_an_empty_schema_keeps_the_others(
    store: KnowledgeStore, conninfo: str
) -> None:
    with psycopg.connect(conninfo) as connection:
        connection.execute("DROP SCHEMA IF EXISTS knowledge_empty_test CASCADE")
        connection.execute("CREATE SCHEMA knowledge_empty_test")
    both = f"{conninfo} options='-c search_path=knowledge_empty_test,knowledge_test,public'"
    KnowledgeStore(both, RecordedEmbedder()).ingest(load_documents()[:1])
    with psycopg.connect(conninfo) as connection:
        connection.execute("DROP SCHEMA knowledge_empty_test CASCADE")
    assert store.get(load_documents()[-1].doc_id)


async def test_setup_problems_explain_the_fix(conninfo: str) -> None:
    arguments = {"query": QUERIES["unrelated"]}
    empty = KnowledgeStore(f"{conninfo} options='-c search_path=nothing'", RecordedEmbedder())
    message = await call_error(create_server(empty), "search_knowledge", arguments)
    assert "scripts.ingest_knowledge" in message

    offline = KnowledgeStore(f"{conninfo} port=1", RecordedEmbedder())
    message = await call_error(create_server(offline), "search_knowledge", arguments)
    assert "docker compose up -d" in message
    assert "password" not in message


def test_every_document_is_split_into_titled_sections() -> None:
    documents = {document.doc_id: document for document in load_documents()}
    runbook = split(documents["runbook-memory-leak-oom"])
    assert [chunk.heading for chunk in runbook] == ["Symptoms", "Diagnosis", "Actions"]
    assert all("Memory leak" in chunk.embedding_text for chunk in runbook)
    postmortem = split(documents["postmortem-2025-10-inventory-oom"])
    assert [chunk.heading for chunk in postmortem] == ["Summary"]


async def test_server_works_as_a_separate_process_over_stdio() -> None:
    fake = {name: "1" for name in ("OPENAI_API_KEY", "POSTGRES_USER", "POSTGRES_PASSWORD")}
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "servers.knowledge_server"],
        cwd=ROOT,
        env={**fake, "POSTGRES_DB": "none"},
    )
    async with Client(parameters) as client:
        assert len((await client.list_tools()).tools) == 2
