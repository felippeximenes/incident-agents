"""Record the embeddings used by the tests: uv run python -m scripts.record_embeddings

Calls OpenAI (paid). Run it after changing a document or a test query, so that the tests keep
using real vectors without network access or a key.
"""

import json
from hashlib import sha256
from pathlib import Path

from openai import OpenAI

from incident_agents.config import load_settings
from incident_agents.llm.openai import OpenAIEmbedder
from servers.knowledge_server.documents import load_documents, split

RECORDINGS = Path(__file__).parents[1] / "tests" / "recordings"
QUERIES_FILE = RECORDINGS / "queries.json"
EMBEDDINGS_FILE = RECORDINGS / "embeddings.json"


def key_of(text: str) -> str:
    return sha256(text.encode()).hexdigest()[:16]


def main() -> None:
    texts = [chunk.embedding_text for document in load_documents() for chunk in split(document)]
    texts += json.loads(QUERIES_FILE.read_text(encoding="utf-8")).values()
    client = OpenAI(api_key=load_settings().openai_api_key.get_secret_value())
    vectors = OpenAIEmbedder(client).embed(texts)
    lines = [
        f"{json.dumps(key_of(text))}: {json.dumps([round(value, 4) for value in vector])}"
        for text, vector in zip(texts, vectors, strict=True)
    ]
    content = "{\n" + ",\n".join(lines) + "\n}\n"
    EMBEDDINGS_FILE.write_text(content, encoding="utf-8", newline="\n")
    print(f"Recorded {len(texts)} embeddings")


if __name__ == "__main__":
    main()
