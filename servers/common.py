"""What the MCP servers share: time window parameters, data location and annotations."""

import os
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AwareDatetime, Field

DEFAULT_DATA_DIR = Path(__file__).parents[1] / "data"
NO_DATA = "No data found. Run: uv run python -m scripts.generate_data"
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

Start = Annotated[
    AwareDatetime, Field(description="Start of the window, e.g. 2026-03-02T14:00:00Z.")
]
End = Annotated[AwareDatetime, Field(description="End of the window, not included.")]


def data_dir() -> Path:
    return Path(os.environ.get("INCIDENT_DATA_DIR", DEFAULT_DATA_DIR))


def check_window(start: AwareDatetime, end: AwareDatetime) -> None:
    if start >= end:
        raise ToolError("start must be before end")


def check_known(kind: str, value: str, available: list[str]) -> None:
    """Fail with a message that lets the agent correct its own call."""
    if value not in available:
        raise ToolError(f"Unknown {kind} '{value}'. Available: {', '.join(available)}")
