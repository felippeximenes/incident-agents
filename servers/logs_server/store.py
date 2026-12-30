"""Read-only access to the log files. Knows nothing about MCP."""

import re
from collections.abc import Iterator
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

Level = Literal["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]

# "waiting=42" and "waiting=17" are the same error. Status codes are kept, since they matter.
VARIABLE_NUMBER = re.compile(r"(?<==)(?<!status=)\d+(?=\s|$)")


class LogEntry(BaseModel):
    timestamp: datetime
    service: str
    level: Level
    message: str
    trace_id: str


class ErrorGroup(BaseModel):
    count: int
    level: Level
    first_seen: datetime
    last_seen: datetime
    example: str


class LogStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    @property
    def services(self) -> list[str]:
        return list(self._entries)

    def find(
        self,
        service: str,
        start: datetime,
        end: datetime,
        level: Level | None = None,
        query: str | None = None,
    ) -> list[LogEntry]:
        """Entries with start <= timestamp < end, oldest first."""
        return list(self._matching(service, start, end, level, query))

    def group_errors(self, service: str, start: datetime, end: datetime) -> list[ErrorGroup]:
        """ERROR and FATAL entries grouped by message, most frequent first."""
        groups: dict[tuple[str, str], ErrorGroup] = {}
        for entry in self._matching(service, start, end):
            if entry.level not in ("ERROR", "FATAL"):
                continue
            key = (entry.level, VARIABLE_NUMBER.sub("<n>", entry.message))
            if group := groups.get(key):
                group.count += 1
                group.last_seen = entry.timestamp
            else:
                groups[key] = ErrorGroup(
                    count=1,
                    level=entry.level,
                    first_seen=entry.timestamp,
                    last_seen=entry.timestamp,
                    example=entry.message,
                )
        return sorted(groups.values(), key=lambda group: -group.count)

    def _matching(
        self,
        service: str,
        start: datetime,
        end: datetime,
        level: Level | None = None,
        query: str | None = None,
    ) -> Iterator[LogEntry]:
        for entry in self._entries[service]:
            if (
                start <= entry.timestamp < end
                and (level is None or entry.level == level)
                and (query is None or query.lower() in entry.message.lower())
            ):
                yield entry

    @cached_property
    def _entries(self) -> dict[str, list[LogEntry]]:
        """Loaded on first use and kept in memory. The files never change while we run."""
        return {
            path.stem: [
                LogEntry.model_validate_json(line)
                for line in path.read_text(encoding="utf-8").splitlines()
            ]
            for path in sorted(self._directory.glob("*.jsonl"))
        }
