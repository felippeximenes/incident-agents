"""Documents and their embeddings in PostgreSQL with pgvector. Knows nothing about MCP."""

from datetime import date

import psycopg
from psycopg.rows import class_row
from pydantic import BaseModel, Field

from incident_agents.llm.base import EMBEDDING_DIMENSIONS, Embedder
from servers.knowledge_server.documents import DocType, Document, split

# Never DROP here: with a search_path of two schemas, DROP falls through to the second one when the
# first is empty, and deletes the tables of someone else.
# No vector index: with a few dozen chunks, comparing all of them is exact and fast.
SCHEMA = f"""
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
CREATE TABLE IF NOT EXISTS documents (
    doc_id text PRIMARY KEY,
    title text NOT NULL,
    type text NOT NULL,
    date date NOT NULL,
    services text[] NOT NULL,
    content text NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id text NOT NULL REFERENCES documents,
    heading text NOT NULL,
    content text NOT NULL,
    embedding vector({EMBEDDING_DIMENSIONS}) NOT NULL
);
TRUNCATE chunks, documents;
"""

# <=> is the cosine distance of pgvector. The inner query keeps the best chunk of each
# document, so one long document cannot fill the whole result.
SEARCH = """
SELECT doc_id, title, type, date, heading, excerpt, round((1 - distance)::numeric, 3) AS score
FROM (
    SELECT DISTINCT ON (d.doc_id)
        d.doc_id, d.title, d.type, d.date, c.heading, c.content AS excerpt,
        c.embedding <=> %(embedding)s::vector AS distance
    FROM chunks c JOIN documents d USING (doc_id)
    WHERE %(doc_type)s::text IS NULL OR d.type = %(doc_type)s
    ORDER BY d.doc_id, distance
) best
ORDER BY distance
LIMIT %(k)s
"""


class SearchHit(BaseModel):
    doc_id: str
    title: str
    type: DocType
    date: date
    heading: str
    excerpt: str
    score: float = Field(description="Similarity from 0 to 1. Higher is closer to the query.")


class KnowledgeStore:
    def __init__(self, conninfo: str, embedder: Embedder) -> None:
        self._conninfo = conninfo
        self._embedder = embedder

    def ingest(self, documents: list[Document]) -> int:
        """Replace the whole knowledge base and return the number of chunks."""
        chunks = [chunk for document in documents for chunk in split(document)]
        embeddings = self._embedder.embed([chunk.embedding_text for chunk in chunks])
        # One transaction: if anything fails, the previous knowledge base stays in place.
        with psycopg.connect(self._conninfo) as connection, connection.cursor() as cursor:
            cursor.execute(SCHEMA)
            cursor.executemany(
                "INSERT INTO documents VALUES "
                "(%(doc_id)s, %(title)s, %(type)s, %(date)s, %(services)s, %(content)s)",
                [document.model_dump() for document in documents],
            )
            cursor.executemany(
                "INSERT INTO chunks (doc_id, heading, content, embedding) "
                "VALUES (%s, %s, %s, %s::vector)",
                [
                    (chunk.doc_id, chunk.heading, chunk.content, str(embedding))
                    for chunk, embedding in zip(chunks, embeddings, strict=True)
                ],
            )
        return len(chunks)

    def is_empty(self) -> bool:
        try:
            with self._connect_read_only() as connection:
                return connection.execute("SELECT 1 FROM documents LIMIT 1").fetchone() is None
        except psycopg.errors.UndefinedTable:
            return True

    def search(self, query: str, k: int, doc_type: DocType | None = None) -> list[SearchHit]:
        parameters = {
            "embedding": str(self._embedder.embed([query])[0]),
            "doc_type": doc_type,
            "k": k,
        }
        with (
            self._connect_read_only() as connection,
            connection.cursor(row_factory=class_row(SearchHit)) as cursor,
        ):
            return cursor.execute(SEARCH, parameters).fetchall()

    def get(self, doc_id: str) -> Document | None:
        with (
            self._connect_read_only() as connection,
            connection.cursor(row_factory=class_row(Document)) as cursor,
        ):
            query = "SELECT * FROM documents WHERE doc_id = %s"
            return cursor.execute(query, [doc_id]).fetchone()

    def _connect_read_only(self) -> psycopg.Connection:
        connection = psycopg.connect(self._conninfo, connect_timeout=5)
        connection.read_only = True
        return connection
