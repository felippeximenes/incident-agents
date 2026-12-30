"""Read the Markdown knowledge base and split it into chunks."""

import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

KNOWLEDGE_DIR = Path(__file__).parents[2] / "knowledge"

DocType = Literal["runbook", "postmortem"]


class Document(BaseModel):
    doc_id: str
    title: str
    type: DocType
    date: date
    services: list[str]
    content: str


class Chunk(BaseModel):
    doc_id: str
    heading: str
    content: str
    # What is embedded. A section like "Actions" means nothing without the document title.
    embedding_text: str


def load_document(path: Path) -> Document:
    _, header, content = path.read_text(encoding="utf-8").split("---\n", 2)
    fields = dict(line.split(": ", 1) for line in header.splitlines())
    services = fields.pop("services").split(", ")
    return Document.model_validate(
        {**fields, "doc_id": path.stem, "services": services, "content": content.strip()}
    )


def load_documents(directory: Path = KNOWLEDGE_DIR) -> list[Document]:
    return [load_document(path) for path in sorted(directory.rglob("*.md"))]


def split(document: Document) -> list[Chunk]:
    """One chunk per section, so each one is about a single thing: symptoms, actions, etc."""
    body = document.content.removeprefix(f"# {document.title}")
    introduction, *sections = re.split(r"^## ", body, flags=re.MULTILINE)
    parts = [("Summary", introduction)]
    for section in sections:
        heading, _, content = section.partition("\n")
        parts.append((heading, content))
    return [
        Chunk(
            doc_id=document.doc_id,
            heading=heading,
            content=content.strip(),
            embedding_text=f"{document.title}\n{heading}\n{content.strip()}",
        )
        for heading, content in parts
        if content.strip()
    ]
