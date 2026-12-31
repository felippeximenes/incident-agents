"""Load the knowledge base into Postgres: uv run python -m scripts.ingest_knowledge

Splits the documents into chunks, embeds them with OpenAI (paid) and replaces the tables.
With --if-empty it does nothing, for free, when there are documents already.
"""

import argparse
import sys

import psycopg

from incident_agents.config import ConfigError
from incident_agents.llm.base import LLMError
from servers.knowledge_server.documents import load_documents
from servers.knowledge_server.setup import open_store


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-empty", action="store_true")
    options = parser.parse_args()
    documents = load_documents()
    try:
        store = open_store()
        if options.if_empty and not store.is_empty():
            print("The knowledge base is already loaded")
            return
        chunks = store.ingest(documents)
    except (ConfigError, LLMError) as error:
        sys.exit(f"Error: {error}")
    except psycopg.OperationalError:
        sys.exit("Error: Postgres is not reachable. Run: docker compose up -d postgres")
    print(f"Ingested {len(documents)} documents as {chunks} chunks")


if __name__ == "__main__":
    main()
