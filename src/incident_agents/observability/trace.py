"""Records every step of an investigation as one JSON line, in a tree of spans.

A span is one step with a start and a duration. Context variables tell which span is the current
one, so each step finds its parent by itself, even when agents run in parallel.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from incident_agents.llm.base import Usage

Kind = Literal["investigation", "agent", "llm", "tool"]


class Span(BaseModel):
    id: str
    parent_id: str | None
    kind: Kind
    name: str
    started_at: datetime
    duration_s: float = 0
    input: str = ""
    output: str = ""
    error: str | None = None
    # Only for calls to the model. The cost is None when the price is unknown.
    model: str | None = None
    usage: Usage | None = None
    cost_usd: float | None = None


_file: ContextVar[Path | None] = ContextVar("trace_file", default=None)
_parent: ContextVar[str | None] = ContextVar("trace_parent", default=None)


@contextmanager
def recording(file: Path) -> Iterator[None]:
    """Append the spans opened inside this block to a file. Without it, spans go nowhere."""
    token = _file.set(file)
    try:
        yield
    finally:
        _file.reset(token)


@contextmanager
def span(kind: Kind, name: str, input_: str = "") -> Iterator[Span]:
    current = Span(
        id=uuid4().hex[:12],
        parent_id=_parent.get(),
        kind=kind,
        name=name,
        started_at=datetime.now(UTC),
        input=input_,
    )
    token = _parent.set(current.id)
    start = perf_counter()
    try:
        yield current
    except BaseException as error:
        # Only the type: the text of an unexpected error could contain anything, even a key.
        current.error = current.error or type(error).__name__
        raise
    finally:
        _parent.reset(token)
        current.duration_s = round(perf_counter() - start, 3)
        _write(current)


def _write(finished: Span) -> None:
    # Written as soon as each step ends, so a crash loses only the steps still running.
    if file := _file.get():
        with file.open("a", encoding="utf-8") as stream:
            stream.write(finished.model_dump_json() + "\n")


def read_trace(file: Path) -> list[Span]:
    spans = []
    for line in file.read_text(encoding="utf-8").splitlines():
        try:
            spans.append(Span.model_validate_json(line))
        except ValidationError:  # Half a line, left by a crash.
            continue
    return sorted(spans, key=lambda item: item.started_at)
