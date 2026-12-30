"""Build the store from the local configuration."""

from openai import OpenAI
from psycopg.conninfo import make_conninfo

from incident_agents.config import DatabaseSettings, load_database_settings, load_settings
from incident_agents.llm.openai import OpenAIEmbedder
from servers.knowledge_server.store import KnowledgeStore


def to_conninfo(settings: DatabaseSettings, **extra: str) -> str:
    return make_conninfo(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        password=settings.password.get_secret_value(),
        dbname=settings.name,
        **extra,
    )


def open_store() -> KnowledgeStore:
    key = load_settings().openai_api_key.get_secret_value()
    embedder = OpenAIEmbedder(OpenAI(api_key=key, timeout=30))
    return KnowledgeStore(to_conninfo(load_database_settings()), embedder)
